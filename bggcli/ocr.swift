import AppKit
import Foundation
import ImageIO
import PDFKit
import Vision

private let maximumDimension = 3600
private let maximumImagePixels = 50_000_000

private enum RecognitionError: Error {
  case unreadableInput
}

private func render(_ page: PDFPage) throws -> CGImage {
  let bounds = page.bounds(for: .cropBox)
  guard bounds.width.isFinite, bounds.height.isFinite, bounds.width > 0, bounds.height > 0 else {
    throw RecognitionError.unreadableInput
  }
  // PDFKit 应用页面旋转、裁切和颜色变换，生成与阅读器一致的页面位图。
  let thumbnail = page.thumbnail(
    of: CGSize(width: maximumDimension, height: maximumDimension), for: .cropBox)
  var rect = CGRect(origin: .zero, size: thumbnail.size)
  guard let image = thumbnail.cgImage(forProposedRect: &rect, context: nil, hints: nil) else {
    throw RecognitionError.unreadableInput
  }
  return image
}

private func thumbnail(_ url: URL) throws -> CGImage {
  guard let source = CGImageSourceCreateWithURL(url as CFURL, [kCGImageSourceShouldCache: false] as CFDictionary),
    let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
    let width = properties[kCGImagePropertyPixelWidth as String] as? Int,
    let height = properties[kCGImagePropertyPixelHeight as String] as? Int,
    width > 0, height > 0, width <= maximumImagePixels / height,
    let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
      kCGImageSourceCreateThumbnailFromImageAlways: true,
      kCGImageSourceCreateThumbnailWithTransform: true,
      kCGImageSourceThumbnailMaxPixelSize: maximumDimension,
    ] as CFDictionary)
  else {
    throw RecognitionError.unreadableInput
  }
  return image
}

private func recognize(_ image: CGImage) throws -> String {
  let request = VNRecognizeTextRequest()
  request.recognitionLevel = .accurate
  request.minimumTextHeight = 0.003
  request.usesLanguageCorrection = false
  // 图标密集的扫描 PDF 关闭逐行自动语言检测，避免长时间阻塞。
  let isPDF = URL(fileURLWithPath: CommandLine.arguments[1]).pathExtension.lowercased() == "pdf"
  let priority = isPDF ? ["en-US", "zh-Hans"] : ["zh-Hans", "en-US"]
  let languages = try request.supportedRecognitionLanguages()
  let preferred = priority.filter { languages.contains($0) }
  if !preferred.isEmpty {
    request.recognitionLanguages = preferred
  }
  try VNImageRequestHandler(cgImage: image).perform([request])
  return (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
}

do {
  guard CommandLine.arguments.count == 2 else { throw RecognitionError.unreadableInput }
  let url = URL(fileURLWithPath: CommandLine.arguments[1])
  let indices = try JSONDecoder().decode([Int].self, from: FileHandle.standardInput.readDataToEndOfFile())
  let pages: [String]
  switch url.pathExtension.lowercased() {
  case "pdf":
    guard let document = PDFDocument(url: url), !document.isLocked,
      indices.allSatisfy({ (0..<document.pageCount).contains($0) })
    else {
      throw RecognitionError.unreadableInput
    }
    // 逐页释放位图与 Vision 请求，原文提取成功的页面不渲染。
    pages = try indices.map { index in
      try autoreleasepool {
        guard let page = document.page(at: index) else { throw RecognitionError.unreadableInput }
        return try recognize(render(page))
      }
    }
  case "jpg", "jpeg", "png":
    guard indices == [0] else { throw RecognitionError.unreadableInput }
    pages = [try autoreleasepool { try recognize(thumbnail(url)) }]
  default:
    throw RecognitionError.unreadableInput
  }
  FileHandle.standardOutput.write(try JSONEncoder().encode(pages))
} catch {
  exit(EXIT_FAILURE)
}
