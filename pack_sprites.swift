import CoreGraphics
import Foundation
import ImageIO

let arguments = CommandLine.arguments
guard arguments.count == 3 else {
    fatalError("usage: swift pack_sprites.swift <sprites folder> <PixelFaces.h>")
}
let source = URL(fileURLWithPath: arguments[1])
let destination = URL(fileURLWithPath: arguments[2])
let ids = ["rodi", "jarvis", "yul", "ludwig", "anne", "argos", "dots"]
let columns = 18, rows = 14, frameCount = 4
let width = columns * frameCount
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let format = CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue

var output = """
// Generated from the editable PNG sprite sheets by pack_sprites.swift.
#pragma once
#include <cstdint>
namespace portraits {
constexpr int16_t kColumns = \(columns);
constexpr int16_t kRows = \(rows);
constexpr int16_t kFrames = \(frameCount);

struct Sprite {
  char rows[kFrames][kRows][kColumns + 1];
  uint16_t palette[9];
};

constexpr Sprite kAssets[] = {

"""

for id in ids {
    let file = source.appendingPathComponent(id + ".png")
    guard let input = CGImageSourceCreateWithURL(file as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(input, 0, nil),
          image.width == width, image.height == rows,
          let context = CGContext(data: nil, width: width, height: rows, bitsPerComponent: 8,
                                  bytesPerRow: width * 4, space: space, bitmapInfo: format) else {
        fatalError("\(id).png must be \(width)×\(rows) pixels")
    }
    context.interpolationQuality = .none
    context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: rows))
    let bytes = context.data!.assumingMemoryBound(to: UInt8.self)
    var palette: [UInt16] = []
    var encodedFrames: [String] = []
    for frame in 0..<frameCount {
        var encodedRows: [String] = []
        for row in 0..<rows {
            var mask = ""
            for column in 0..<columns {
                let pixel = (row * width + frame * columns + column) * 4
                let alpha = bytes[pixel + 3]
                if alpha == 0 {
                    mask.append(".")
                    continue
                }
                guard alpha == 255 else { fatalError("\(id): use fully opaque or transparent pixels") }
                let color = (UInt16(bytes[pixel] >> 3) << 11)
                          | (UInt16(bytes[pixel + 1] >> 2) << 5) | UInt16(bytes[pixel + 2] >> 3)
                if !palette.contains(color) { palette.append(color) }
                guard palette.count <= 9 else { fatalError("\(id): use at most nine opaque colors") }
                mask += String(palette.firstIndex(of: color)! + 1)
            }
            encodedRows.append("\"\(mask)\"")
        }
        encodedFrames.append("{\(encodedRows.joined(separator: ",\n        "))}")
    }
    let inks = palette.map { String(format: "0x%04x", $0) }.joined(separator: ", ")
    output += "    // \(id)\n    {{\(encodedFrames.joined(separator: ",\n      "))},\n     {\(inks)}},\n"
}
output += "};\nconstexpr uint8_t kCount = sizeof(kAssets) / sizeof(kAssets[0]);\n"
output += "}  // namespace portraits\n"
try output.write(to: destination, atomically: true, encoding: .utf8)
