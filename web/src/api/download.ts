// The file download helpers shared by the report and workspace exports: the name the server gave a file, and the save of
// a blob under that name (an anchor with an object URL, released after a second).

// The file name the server gives: the RFC 5987 `filename*` when present, else the plain `filename`, else `fallback`.
export function fileName(disposition: string | null, fallback: string): string {
  const header = disposition ?? "";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // A broken escape falls through to the plain name.
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain ? plain[1].trim() : fallback;
}

// The blob as a download: an anchor with the object URL, released after a second.
export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
