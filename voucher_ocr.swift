import Foundation
import AppKit
import Vision
import PDFKit

func recognize(_ image: CGImage) throws -> String {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.usesLanguageCorrection = true
    try VNImageRequestHandler(cgImage: image).perform([request])
    return (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
}

do {
    let url = URL(fileURLWithPath: CommandLine.arguments[1])
    var output = ""
    if url.pathExtension.lowercased() == "pdf", let document = PDFDocument(url: url) {
        for index in 0..<min(document.pageCount, 8) {
            guard let page = document.page(at: index) else { continue }
            let extracted = page.string ?? ""
            if extracted.trimmingCharacters(in: .whitespacesAndNewlines).count > 30 {
                output += extracted + "\n"
            } else {
                let image = page.thumbnail(of: NSSize(width: 1800, height: 2400), for: .mediaBox)
                if let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) {
                    output += try recognize(cg) + "\n"
                }
            }
        }
    } else if let image = NSImage(contentsOf: url), let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) {
        output = try recognize(cg)
    }
    let data = try JSONSerialization.data(withJSONObject: ["text": output])
    FileHandle.standardOutput.write(data)
} catch {
    FileHandle.standardError.write(Data(("无法读取凭证文字：" + String(describing: error)).utf8))
    exit(1)
}
