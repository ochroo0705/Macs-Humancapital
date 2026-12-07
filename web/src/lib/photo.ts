// The employee photo is an /api path (/api/v1/employees/<pk>/photo) served same-origin by the API, in dev too (the
// Vite server proxies /api). A photo URL is used as it comes, so this module needs no origin.
export function photoSrc(url: string): string {
  return url;
}

// `photo_srcset` is "<url> 2x, <url> 3x". Returned as it comes, undefined when empty.
export function photoSrcSet(srcset: string): string | undefined {
  return srcset || undefined;
}
