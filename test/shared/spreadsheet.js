/**
 * Bộ đọc danh sách sản phẩm & mô tả từ tệp Excel (.xlsx như srcold/SP.xlsx),
 * CSV (.csv như srcold/SP.csv) hoặc văn bản thuần (mỗi dòng 1 sản phẩm).
 * Chạy 100% thuần trình duyệt bằng DecompressionStream (không cần thư viện ngoài, tuân thủ CSP MV3).
 */

const HEADER_KEYWORDS = new Set([
  "product_name",
  "product",
  "tên sản phẩm",
  "ten san pham",
  "sản phẩm",
  "san pham",
  "name",
  "sp",
  "stt"
]);

/**
 * Tách dòng CSV chuẩn (hỗ trợ dấu ngoặc kép, dấu phẩy hoặc chấm phẩy).
 */
export function parseCsvRows(text) {
  const cleaned = String(text || "").replace(/^\uFEFF/, "");
  const lines = [];
  let row = [];
  let cell = "";
  let inQuotes = false;

  // Tự động nhận diện dấu phân cách ',' hay ';' ở dòng đầu
  const firstLine = cleaned.split(/\r?\n/, 1)[0] || "";
  const delimiter =
    !firstLine.includes(",") && firstLine.includes(";") ? ";" : ",";

  for (let i = 0; i < cleaned.length; i++) {
    const ch = cleaned[i];
    const next = cleaned[i + 1];
    if (inQuotes) {
      if (ch === '"' && next === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === delimiter) {
      row.push(cell.trim());
      cell = "";
    } else if (ch === "\r" && next === "\n") {
      row.push(cell.trim());
      if (row.some(Boolean)) lines.push(row);
      row = [];
      cell = "";
      i++;
    } else if (ch === "\n" || ch === "\r") {
      row.push(cell.trim());
      if (row.some(Boolean)) lines.push(row);
      row = [];
      cell = "";
    } else {
      cell += ch;
    }
  }
  row.push(cell.trim());
  if (row.some(Boolean)) lines.push(row);
  return lines;
}

/**
 * Giải nén mảng byte deflate-raw bằng Web API DecompressionStream có sẵn trong Chromium.
 */
async function inflateRaw(compressedBytes) {
  const ds = new DecompressionStream("deflate-raw");
  const writer = ds.writable.getWriter();
  writer.write(compressedBytes);
  writer.close();
  const response = new Response(ds.readable);
  const ab = await response.arrayBuffer();
  return new Uint8Array(ab);
}

/**
 * Trích xuất các tệp XML bên trong file ZIP (.xlsx) từ Central Directory chuẩn.
 */
async function unzipEntries(arrayBuffer) {
  const bytes = new Uint8Array(arrayBuffer);
  const view = new DataView(arrayBuffer);

  // Tìm End of Central Directory (EOCD - signature 0x06054b50)
  let eocdOffset = -1;
  const minPos = Math.max(0, bytes.length - 65557);
  for (let i = bytes.length - 22; i >= minPos; i--) {
    if (view.getUint32(i, true) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error("Tệp .xlsx không đúng định dạng ZIP chuẩn.");
  }

  const totalEntries = view.getUint16(eocdOffset + 10, true);
  const cdOffset = view.getUint32(eocdOffset + 16, true);
  const decoder = new TextDecoder("utf-8");
  const entries = new Map();

  let ptr = cdOffset;
  for (let idx = 0; idx < totalEntries; idx++) {
    if (view.getUint32(ptr, true) !== 0x02014b50) break;
    const method = view.getUint16(ptr + 10, true);
    const compSize = view.getUint32(ptr + 20, true);
    const nameLen = view.getUint16(ptr + 28, true);
    const extraLen = view.getUint16(ptr + 30, true);
    const commentLen = view.getUint16(ptr + 32, true);
    const localHeaderOffset = view.getUint32(ptr + 42, true);

    const fileName = decoder.decode(bytes.subarray(ptr + 46, ptr + 46 + nameLen));
    ptr += 46 + nameLen + extraLen + commentLen;

    if (
      fileName === "xl/sharedStrings.xml" ||
      fileName.startsWith("xl/worksheets/sheet")
    ) {
      const localNameLen = view.getUint16(localHeaderOffset + 26, true);
      const localExtraLen = view.getUint16(localHeaderOffset + 28, true);
      const dataStart = localHeaderOffset + 30 + localNameLen + localExtraLen;
      const rawSlice = bytes.subarray(dataStart, dataStart + compSize);
      let contentBytes;
      if (method === 0) {
        contentBytes = rawSlice;
      } else if (method === 8) {
        contentBytes = await inflateRaw(rawSlice);
      } else {
        continue;
      }
      entries.set(fileName, decoder.decode(contentBytes));
    }
  }
  return entries;
}

/**
 * Chuyển mã cột Excel ("A", "B", "AA") thành chỉ số 0-based.
 */
function colRefToIndex(cellRef) {
  const letters = (String(cellRef || "").match(/^[A-Z]+/i) || ["A"])[0].toUpperCase();
  let col = 0;
  for (let i = 0; i < letters.length; i++) {
    col = col * 26 + (letters.charCodeAt(i) - 64);
  }
  return Math.max(0, col - 1);
}

/**
 * Đọc mảng 2 chiều các dòng từ tệp .xlsx.
 */
export async function parseXlsxRows(arrayBuffer) {
  const entries = await unzipEntries(arrayBuffer);
  const parser = new DOMParser();

  // 1. Đọc bảng chuỗi dùng chung sharedStrings.xml
  const sharedStrings = [];
  const ssXml = entries.get("xl/sharedStrings.xml");
  if (ssXml) {
    const doc = parser.parseFromString(ssXml, "application/xml");
    const siNodes = doc.getElementsByTagName("si");
    for (let i = 0; i < siNodes.length; i++) {
      const tNodes = siNodes[i].getElementsByTagName("t");
      let combined = "";
      for (let j = 0; j < tNodes.length; j++) {
        combined += tNodes[j].textContent || "";
      }
      sharedStrings.push(combined.trim());
    }
  }

  // 2. Lấy sheet đầu tiên
  const sheetKey =
    entries.has("xl/worksheets/sheet1.xml")
      ? "xl/worksheets/sheet1.xml"
      : Array.from(entries.keys()).find((k) => k.startsWith("xl/worksheets/sheet"));

  if (!sheetKey) {
    throw new Error("Không tìm thấy trang tính trong tệp .xlsx.");
  }

  const sheetDoc = parser.parseFromString(entries.get(sheetKey), "application/xml");
  const rowNodes = sheetDoc.getElementsByTagName("row");
  const rows = [];

  for (let r = 0; r < rowNodes.length; r++) {
    const cNodes = rowNodes[r].getElementsByTagName("c");
    const rowArr = [];
    for (let c = 0; c < cNodes.length; c++) {
      const cellEl = cNodes[c];
      const ref = cellEl.getAttribute("r") || "";
      const colIdx = ref ? colRefToIndex(ref) : c;
      const cellType = cellEl.getAttribute("t") || "";
      let val = "";

      if (cellType === "s") {
        const vNode = cellEl.getElementsByTagName("v")[0];
        const sIdx = vNode ? Number(vNode.textContent) : -1;
        val = sIdx >= 0 && sIdx < sharedStrings.length ? sharedStrings[sIdx] : "";
      } else if (cellType === "inlineStr") {
        const tNodes = cellEl.getElementsByTagName("t");
        for (let k = 0; k < tNodes.length; k++) {
          val += tNodes[k].textContent || "";
        }
      } else {
        const vNode = cellEl.getElementsByTagName("v")[0];
        val = vNode ? vNode.textContent || "" : "";
      }
      rowArr[colIdx] = String(val).trim();
    }
    if (rowArr.some(Boolean)) {
      rows.push(rowArr.map((item) => item || ""));
    }
  }
  return rows;
}

/**
 * Chuẩn hóa bảng dòng thành danh sách đối tượng metadata:
 * Hỗ trợ cả file chỉ có 1 cột [product_name] (như SP.xlsx / SP.csv)
 * hoặc nhiều cột [product_name, caption, hashtags].
 */
export function normalizeMetadataRows(rows) {
  if (!rows || !rows.length) return [];

  let startIdx = 0;
  let productCol = 0;
  let captionCol = -1;
  let hashtagCol = -1;

  const firstRowLower = rows[0].map((c) => String(c || "").toLowerCase().trim());
  const looksLikeHeader = firstRowLower.some(
    (c) =>
      HEADER_KEYWORDS.has(c) ||
      c.includes("product") ||
      c.includes("sản phẩm") ||
      c.includes("caption") ||
      c.includes("mô tả") ||
      c.includes("hashtag")
  );

  if (looksLikeHeader) {
    startIdx = 1;
    firstRowLower.forEach((col, idx) => {
      if (col.includes("product") || col.includes("sản phẩm") || col === "sp" || col === "name") {
        productCol = idx;
      } else if (col.includes("caption") || col.includes("mô tả") || col.includes("mo ta") || col.includes("content")) {
        captionCol = idx;
      } else if (col.includes("hashtag") || col.includes("tag")) {
        hashtagCol = idx;
      }
    });
  } else if (rows[0].length >= 2) {
    captionCol = 1;
    if (rows[0].length >= 3) hashtagCol = 2;
  }

  const items = [];
  for (let i = startIdx; i < rows.length; i++) {
    const r = rows[i];
    const product = String(r[productCol] || "").trim();
    const caption = captionCol >= 0 ? String(r[captionCol] || "").trim() : "";
    const hashtags = hashtagCol >= 0 ? String(r[hashtagCol] || "").trim() : "";
    if (!product && !caption && !hashtags) continue;
    items.push({
      index: items.length + 1,
      product,
      caption,
      hashtags
    });
  }
  return items;
}

/**
 * Đọc trực tiếp một đối tượng File (.xlsx, .csv, .txt) thành danh sách metadata.
 */
export async function parseMetadataFile(file) {
  const name = String(file?.name || "").toLowerCase();
  if (name.endsWith(".xlsx")) {
    const buffer = await file.arrayBuffer();
    const rows = await parseXlsxRows(buffer);
    return normalizeMetadataRows(rows);
  }
  const text = await file.text();
  const rows = parseCsvRows(text);
  return normalizeMetadataRows(rows);
}
