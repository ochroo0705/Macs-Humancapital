// The port of isRelativePath in app/static/js/thread_store.js: a path the assistant panel may link to on its own site.
// One "/" first and not "//" or "/\" (a browser reads those as another host), no spaces or control characters, and at
// most 2000 characters (MAX_FIELD in thread_store.js).
const MAX_PATH = 2000;
const RELATIVE_PATH = /^\/(?![/\\])[^\x00-\x20\x7f]*$/;

export function isRelativePath(path: string): boolean {
  return path.length <= MAX_PATH && RELATIVE_PATH.test(path);
}
