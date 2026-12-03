import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components, operations } from "./schema";

export type CompanyFormOut = components["schemas"]["CompanyFormOut"];
export type CompanyField = components["schemas"]["CompanyFieldOut"];
export type CompanySaveOut = components["schemas"]["CompanySaveOut"];
// The values a save sends: field name -> string, boolean or list of strings (module switches are module_<key>).
export type CompanyValues = Record<string, string | boolean | string[]>;

// The body of the page save, as the API declares it (the logo file is added by the serializer).
type SaveBody = NonNullable<
  operations["api_admin_company_company_save"]["requestBody"]
>["content"]["multipart/form-data"];

// Query key of the company page. One key: the page is one form.
export const companyKeys = {
  form: () => ["admin-company", "form"] as const,
};

// The company settings page. Always refetched when shown (staleTime 0): the values are what the user edits.
export function useCompanyForm() {
  return useQuery({
    queryKey: companyKeys.form(),
    retry: retryMe,
    staleTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-company");
      // Not a no-op: the GET's inline response type spells a choice string[][] (tsc fails without this cast), while the
      // component CompanyFieldOut says [string, string][]. The component is a subtype of the inline type, so this only narrows.
      return unwrapQuery<CompanyFormOut>(result as Settled<CompanyFormOut>, "admin request failed");
    },
  });
}

// The multipart body of the save: values_json, logo_clear and the logo file when one is chosen.
function companyFormData(body: SaveBody, logo: File | null): FormData {
  const form = new FormData();
  form.append("values_json", body.values_json);
  form.append("logo_clear", body.logo_clear ? "true" : "false");
  if (logo) {
    form.append("logo", logo);
  }
  return form;
}

export type CompanySaveVars = {
  values: CompanyValues;
  logo: File | null;
  logoClear: boolean;
};

// Saves the company settings in one request. A refusal answers 200 with ok false and writes nothing, so nothing is
// refreshed then. On ok the company form and the admin home (its counts and recent actions) are refreshed.
export function useSaveCompany() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ values, logo, logoClear }: CompanySaveVars) => {
      const body: SaveBody = {
        values_json: JSON.stringify(values),
        logo_clear: logoClear,
      };
      return postWithCsrfRetry<CompanySaveOut>(queryClient, () =>
        api.POST("/api/v1/admin-company", {
          body,
          bodySerializer: (formBody) => companyFormData(formBody, logo),
        }),
      );
    },
    onSuccess: (result) => {
      if (result.ok) {
        return Promise.all([
          queryClient.invalidateQueries({ queryKey: companyKeys.form() }),
          queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
        ]);
      }
    },
  });
}
