import Foundation
import PDFKit

guard CommandLine.arguments.count == 2,
  let document = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])),
  !document.isLocked,
  document.pageCount > 0
else {
  exit(EXIT_FAILURE)
}

// 无可选文字的页面也占一页，避免后续页码错位。
let pages = (0..<document.pageCount).map { index in
  document.page(at: index)?.string ?? ""
}

do {
  FileHandle.standardOutput.write(try JSONEncoder().encode(pages))
} catch {
  exit(EXIT_FAILURE)
}
