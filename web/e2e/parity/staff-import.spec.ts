import { expect, test, type Page } from "@playwright/test";
import { DJANGO_URL, openPath, parity } from "./harness";

// Staff import wizard, step 6f: Django's pages (employees/staff_import/views.py, templates employees/import_*.html) against
// the React pages (screens/staffImport/UploadPage.tsx, MapPage.tsx, PreviewPage.tsx). Run as `hr` (signIn: true), at 1280
// and 375 px, light and dark (harness defaults).
//
// Read only on the people: no run is submitted (the «N ажилтныг импортлох» button and the errors-only download are never
// clicked), so no staff record is created. The map and preview scenarios DO create drafts in the demo database: one per viewport and theme
// (four runs each, so eight in total when both run). The drafts are test data, which the user may delete. The
// spec uploads a small workbook through Django's upload page (setup, the same on both sides, Django first), and the React
// side then opens that draft by its id. Drafts are purged after 7 days. Those scenarios write drafts, so they are skipped
// unless PARITY_STAFF_IMPORT_DRAFTS=1 (the upload page scenario is always read only).
//
// The workbook is built here (no xlsx writer in web/package.json): a minimal .xlsx with one sheet, the five headings the
// matcher knows (овог, нэр, ажилд орсон огноо, хэлтэс, албан тушаал) and two rows. The map page therefore opens with every
// column already matched by heading, and «Урьдчилан харах» (Django) saves the map without changes. The department and
// position are new in the demo (so the preview lists them as new); the preview saves nothing.
//
// Same address on both sides: /employees/import/ for the upload page. The draft pages use the id the Django upload made,
// so the React side never guesses it.
//
// Known differences are listed in EXPECTED_DIFFS.md under «Step 6f». Not run yet (no live servers in this session): the
// first run decides which limits and masks stay.

test.setTimeout(120_000);

const UPLOAD = "/employees/import/";
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const DJANGO_ORIGIN = new URL(DJANGO_URL).origin;
const DRAFT_MAP = /\/employees\/import\/([0-9a-f-]{36})\/map\/$/;
// The map page's AI line: Django's #ai-status box and React's role=status box. Its text depends on the timing of the AI
// call (waiting, then the count, the none line or the failed line), so both are masked in the map comparison.
const AI_LINE = ["#ai-status", '[role="status"]'];

// The id of the draft the Django upload made in this test. Each draft scenario uploads its own, on the Django side first.
let draftId: string | null = null;

function onDjango(page: Page): boolean {
  return new URL(page.url()).origin === DJANGO_ORIGIN;
}

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await expect(page.locator("h1").first()).toBeVisible();
}

// --- A minimal .xlsx (a zip of XML parts, stored without compression) ----------------------------------------------

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(data: Buffer): number {
  let c = 0xffffffff;
  for (const byte of data) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function zip(files: { name: string; data: Buffer }[]): Buffer {
  const parts: Buffer[] = [];
  const central: Buffer[] = [];
  let offset = 0;
  for (const file of files) {
    const name = Buffer.from(file.name, "utf8");
    const crc = crc32(file.data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6); // names are UTF-8
    local.writeUInt16LE(0, 8); // stored
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(file.data.length, 18);
    local.writeUInt32LE(file.data.length, 22);
    local.writeUInt16LE(name.length, 26);
    parts.push(local, name, file.data);

    const entry = Buffer.alloc(46);
    entry.writeUInt32LE(0x02014b50, 0);
    entry.writeUInt16LE(20, 4);
    entry.writeUInt16LE(20, 6);
    entry.writeUInt16LE(0x0800, 8);
    entry.writeUInt32LE(crc, 16);
    entry.writeUInt32LE(file.data.length, 20);
    entry.writeUInt32LE(file.data.length, 24);
    entry.writeUInt16LE(name.length, 28);
    entry.writeUInt32LE(offset, 42);
    central.push(entry, name);
    offset += local.length + name.length + file.data.length;
  }
  const directory = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...parts, directory, end]);
}

const escapeXml = (text: string): string =>
  text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const HEADINGS = ["Овог", "Нэр", "Ажилд орсон огноо", "Хэлтэс", "Албан тушаал"];
const ROWS = [
  ["Бат", "Доржийн", "2026-01-05", "Тест хэлтэс", "Тест албан тушаал"],
  ["Оюу", "Гантөмөр", "2026-01-06", "Тест хэлтэс", "Тест албан тушаал"],
];

function workbook(): Buffer {
  const letters = "ABCDE";
  const sheetRows = [HEADINGS, ...ROWS]
    .map(
      (row, r) =>
        `<row r="${r + 1}">${row
          .map((text, c) => `<c r="${letters[c]}${r + 1}" t="inlineStr"><is><t>${escapeXml(text)}</t></is></c>`)
          .join("")}</row>`,
    )
    .join("");
  const xml = (body: string) => `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n${body}`;
  return zip([
    {
      name: "[Content_Types].xml",
      data: Buffer.from(
        xml(
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
            '<Default Extension="xml" ContentType="application/xml"/>' +
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' +
            "</Types>",
        ),
        "utf8",
      ),
    },
    {
      name: "_rels/.rels",
      data: Buffer.from(
        xml(
          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>' +
            "</Relationships>",
        ),
        "utf8",
      ),
    },
    {
      name: "xl/workbook.xml",
      data: Buffer.from(
        xml(
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' +
            '<sheets><sheet name="Ажилтнууд" sheetId="1" r:id="rId1"/></sheets></workbook>',
        ),
        "utf8",
      ),
    },
    {
      name: "xl/_rels/workbook.xml.rels",
      data: Buffer.from(
        xml(
          '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>' +
            "</Relationships>",
        ),
        "utf8",
      ),
    },
    {
      name: "xl/worksheets/sheet1.xml",
      data: Buffer.from(
        xml(
          `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${sheetRows}</sheetData></worksheet>`,
        ),
        "utf8",
      ),
    },
  ]);
}

// --- Steps ----------------------------------------------------------------------------------------------------------

// Opens the map page of a new draft. Django first (the harness runs each step on Django, then on React): Django uploads
// the workbook through its own upload page and the spec reads the draft id from the address it lands on. React then opens
// that same draft's map page.
async function openNewDraftMap(page: Page): Promise<void> {
  test.skip(!process.env.PARITY_STAFF_IMPORT_DRAFTS, "writes one draft to the demo database: set PARITY_STAFF_IMPORT_DRAFTS=1");
  if (onDjango(page)) {
    await page.locator('input[name="file"]').setInputFiles({ name: "staff.xlsx", mimeType: XLSX, buffer: workbook() });
    await page.getByRole("button", { name: "Үргэлжлүүлэх" }).click();
    await page.waitForURL(DRAFT_MAP);
    draftId = DRAFT_MAP.exec(page.url())?.[1] ?? null;
    expect(draftId, "the Django upload made a draft and landed on its map page").not.toBeNull();
  }
  expect(draftId, "the Django side ran first and set the draft id").not.toBeNull();
  await openPath(page, `/employees/import/${draftId}/map/`);
  await settle(page);
}

// Saves the map unchanged (Django's «Урьдчилан харах») on the Django side, so the draft is at the preview step, then opens
// the same draft's preview page on the React side. Nothing is run: the preview is read only.
async function openPreview(page: Page): Promise<void> {
  test.skip(!process.env.PARITY_STAFF_IMPORT_DRAFTS, "writes one draft to the demo database: set PARITY_STAFF_IMPORT_DRAFTS=1");
  if (onDjango(page)) {
    await page.waitForLoadState("networkidle");
    await page.getByRole("button", { name: "Урьдчилан харах" }).click();
    await page.waitForURL(/\/employees\/import\/[0-9a-f-]{36}\/preview\/$/);
  } else {
    await openPath(page, `/employees/import/${draftId}/preview/`);
  }
  await settle(page);
}

// --- Scenarios ------------------------------------------------------------------------------------------------------

// Upload page, read only: the file box, the template and recent-list lines. Both widths, light and dark.
const openUpload = async (page: Page): Promise<void> => {
  await openPath(page, UPLOAD);
  await settle(page);
};

parity("staff import: upload page", UPLOAD, UPLOAD, [openUpload], { signIn: true });

// Map page of a new draft. The AI line is masked (its text depends on the model's timing); the select widgets differ in
// look (React's shared Select, Django's native select), so the limit is a little wider than the default.
parity("staff import: map page of a new draft", UPLOAD, UPLOAD, [openNewDraftMap], {
  signIn: true,
  mask: AI_LINE,
  maxDiffPixelRatio: 0.035,
});

// Preview page of the same kind of draft, after the map is saved unchanged on the Django side.
parity("staff import: preview page of a mapped draft", UPLOAD, UPLOAD, [openNewDraftMap, openPreview], {
  signIn: true,
  mask: AI_LINE,
  maxDiffPixelRatio: 0.035,
});
