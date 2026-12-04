import type { ReactNode } from "react";
import { BOXED } from "../../../widgets/FormFields";

// The small parts of the admin user form: the red error lines, the text boxes and the three switches with their
// Mongolian labels and help texts (app/accounts/admin.py SWITCH_LABELS).

export const HELP = "mt-1 pl-1 text-sm text-slate-500";
export const FIELD_CLASS = `${BOXED} mt-1 min-h-11`;

export const SWITCHES = [
  {
    key: "is_active",
    label: "Идэвхтэй",
    help: "Унтраавал нэвтэрч чадахгүй, мэдээлэл нь устахгүй. Ажлаас гарсан хүнд унтраана.",
  },
  {
    key: "is_staff",
    label: "Удирдлагын хэсэгт нэвтрэх",
    help: "Энэ удирдлагын хэсэгт (/admin) нэвтэрнэ. Юу хийж болох нь доорх эрхээс хамаарна. Хүний нөөцийн үндсэн дэлгэцүүдэд хэрэггүй.",
  },
  {
    key: "is_superuser",
    label: "Бүх эрхтэй (супер админ)",
    help: "Доорх бүлэг, эрхээс үл хамааран бүх зүйлийг харж, засна (цалин, хувийн мэдээлэл ч мөн). Зөвхөн техникийн админд.",
  },
] as const;

// The red lines under a box (or under a group of controls), each one a message from the server.
export function ErrorLines({ id, messages }: { id?: string; messages: string[] }): ReactNode {
  if (messages.length === 0) return null;
  return (
    <div id={id} className="space-y-1">
      {messages.map((message, index) => (
        <p key={index} className="mt-1 text-sm text-red-600">
          {message}
        </p>
      ))}
    </div>
  );
}

// A labelled box that shows its errors under it and marks them on the box for assistive tech.
export function TextField({
  id,
  label,
  value,
  onChange,
  errors,
  disabled,
  type = "text",
}: {
  id: string;
  label: string;
  value: string;
  onChange: (next: string) => void;
  errors: string[];
  disabled: boolean;
  type?: string;
}): ReactNode {
  const errorId = `${id}-error`;
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-slate-700">
        {label}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={errors.length > 0 ? true : undefined}
        aria-describedby={errors.length > 0 ? errorId : undefined}
        className={FIELD_CLASS}
      />
      <ErrorLines id={errorId} messages={errors} />
    </div>
  );
}
