import CoreGraphics
import CoreText
import Foundation

let width = 416
let height = 72
let data = FileHandle.standardInput.readDataToEndOfFile()
let title = String(decoding: data, as: UTF8.self)
let font = CTFontCreateWithName("AppleSDGothicNeo-Bold" as CFString, 32, nil)
let attributes: [NSAttributedString.Key: Any] = [
    NSAttributedString.Key(kCTFontAttributeName as String): font,
    NSAttributedString.Key(kCTForegroundColorAttributeName as String): CGColor(gray: 1, alpha: 1),
]
let text = NSAttributedString(string: title, attributes: attributes)
let token = CTLineCreateWithAttributedString(NSAttributedString(string: "…", attributes: attributes))
let typesetter = CTTypesetterCreateWithAttributedString(text)
let lineWidth = Double(width - 8)
let firstLength = CTTypesetterSuggestLineBreak(typesetter, 0, lineWidth)
let twoLines = firstLength > 0 && firstLength < text.length

guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                              bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
                              bitmapInfo: CGImageAlphaInfo.none.rawValue),
      let pixels = context.data?.assumingMemoryBound(to: UInt8.self) else {
    exit(EXIT_FAILURE)
}

context.setFillColor(gray: 0, alpha: 1)
context.fill(CGRect(x: 0, y: 0, width: width, height: height))
context.setShouldAntialias(true)
context.textMatrix = .identity

func draw(_ source: CTLine, baseline: CGFloat) {
    let line = CTLineGetTypographicBounds(source, nil, nil, nil) <= lineWidth
        ? source : CTLineCreateTruncatedLine(source, lineWidth, .end, token) ?? token
    let lineWidth = CTLineGetTypographicBounds(line, nil, nil, nil)
    context.textPosition = CGPoint(x: floor((Double(width) - lineWidth) / 2), y: baseline)
    CTLineDraw(line, context)
}

if twoLines {
    let first = CTTypesetterCreateLine(typesetter, CFRange(location: 0, length: firstLength))
    let remaining = text.attributedSubstring(from: NSRange(location: firstLength,
                                                           length: text.length - firstLength))
    draw(first, baseline: 43)
    draw(CTLineCreateWithAttributedString(remaining), baseline: 10)
} else {
    draw(CTLineCreateWithAttributedString(text), baseline: 25)
}

var bitmap = Data(repeating: 0, count: width / 8 * height)
bitmap.withUnsafeMutableBytes { (buffer: UnsafeMutableRawBufferPointer) in
    for pixel in 0..<(width * height) where pixels[pixel] >= 80 {
        buffer[pixel / 8] |= UInt8(0x80 >> (pixel % 8))
    }
}
FileHandle.standardOutput.write(bitmap)
