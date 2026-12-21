import AppKit
import Foundation
import ImageIO
import UniformTypeIdentifiers

private let columns = 6
private let rows = 6
private let cellWidth = 200
private let cellHeight = 178

private struct Photo: Decodable {
  let id: Int
  let category: String
  let path: String
}

private struct Sheet: Decodable {
  let output: String
  let images: [Photo]
}

private enum SheetError: Error {
  case invalidImage, invalidCanvas, invalidOutput
}

private func thumbnail(_ path: String) throws -> CGImage {
  let url = URL(fileURLWithPath: path)
  guard let source = CGImageSourceCreateWithURL(url as CFURL, [kCGImageSourceShouldCache: false] as CFDictionary),
    let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
      kCGImageSourceCreateThumbnailFromImageAlways: true,
      kCGImageSourceCreateThumbnailWithTransform: true,
      kCGImageSourceThumbnailMaxPixelSize: 400,
    ] as CFDictionary)
  else { throw SheetError.invalidImage }
  return image
}

private func draw(_ photo: Photo, cell: CGRect, context: CGContext) throws {
  let image = try thumbnail(photo.path)
  let area = CGRect(x: cell.minX + 8, y: cell.minY + 31, width: cell.width - 16, height: cell.height - 39)
  // 统一缩放比例，宽图和高图都只留白，完整保留画面。
  let scale = min(area.width / CGFloat(image.width), area.height / CGFloat(image.height))
  let size = CGSize(width: CGFloat(image.width) * scale, height: CGFloat(image.height) * scale)
  context.draw(image, in: CGRect(x: area.midX - size.width / 2, y: area.midY - size.height / 2,
                                  width: size.width, height: size.height))
  context.setStrokeColor(gray: 0.86, alpha: 1)
  context.setLineWidth(1)
  context.stroke(cell.insetBy(dx: 0.5, dy: 0.5))

  let caption = NSMutableAttributedString(string: "#\(photo.id)  ", attributes: [
    .font: NSFont.monospacedDigitSystemFont(ofSize: 16, weight: .semibold),
    .foregroundColor: NSColor(white: 0.12, alpha: 1),
  ])
  caption.append(NSAttributedString(string: photo.category, attributes: [
    .font: NSFont.systemFont(ofSize: 14, weight: .medium),
    .foregroundColor: NSColor(white: 0.24, alpha: 1),
  ]))
  caption.draw(at: CGPoint(x: cell.minX + 8, y: cell.minY + 6))
}

private func render(_ sheet: Sheet) throws {
  guard !sheet.images.isEmpty, sheet.images.count <= columns * rows else { throw SheetError.invalidCanvas }
  let width = columns * cellWidth
  let height = rows * cellHeight
  guard let context = CGContext(
    data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
    space: CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB(),
    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
  ) else { throw SheetError.invalidCanvas }
  context.setFillColor(gray: 1, alpha: 1)
  context.fill(CGRect(x: 0, y: 0, width: width, height: height))
  context.interpolationQuality = .high
  NSGraphicsContext.saveGraphicsState()
  NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
  defer { NSGraphicsContext.restoreGraphicsState() }
  for (index, photo) in sheet.images.enumerated() {
    try autoreleasepool {
      let x = (index % columns) * cellWidth
      let y = (rows - 1 - index / columns) * cellHeight
      try draw(photo, cell: CGRect(x: x, y: y, width: cellWidth, height: cellHeight), context: context)
    }
  }
  guard let image = context.makeImage(),
    let destination = CGImageDestinationCreateWithURL(
      URL(fileURLWithPath: sheet.output) as CFURL, UTType.png.identifier as CFString, 1, nil
    )
  else { throw SheetError.invalidOutput }
  CGImageDestinationAddImage(destination, image, nil)
  guard CGImageDestinationFinalize(destination) else { throw SheetError.invalidOutput }
}

do {
  let sheets = try JSONDecoder().decode([Sheet].self, from: FileHandle.standardInput.readDataToEndOfFile())
  for sheet in sheets {
    try autoreleasepool { try render(sheet) }
  }
} catch {
  exit(EXIT_FAILURE)
}
