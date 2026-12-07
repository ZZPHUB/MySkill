#!/usr/bin/env swift
// PDF text extraction and page rendering with explicit page markers.
//
// Usage:
//   swift PdfTool.swift check   <PdfPath> [StartPage] [EndPage]
//   swift PdfTool.swift extract <PdfPath> [StartPage] [EndPage]
//   swift PdfTool.swift render  <PdfPath> <OutDir> [StartPage] [EndPage] [Dpi]
//
// Output:
//   check   -> TSV table: Page, Chars, Status (Text / Image / Garbled)
//   extract -> ===== PAGE N ===== followed by the page text
//   render  -> Page-001.png, Page-002.png, ... in OutDir
//
// Naming convention: all project-owned variables and functions use PascalCase.
// Framework API names keep their required spelling.

import Foundation
import PDFKit
import AppKit

func PrintUsage() {
    let Usage = """
    Usage:
      swift PdfTool.swift check   <PdfPath> [StartPage] [EndPage]
      swift PdfTool.swift extract <PdfPath> [StartPage] [EndPage]
      swift PdfTool.swift render  <PdfPath> <OutDir> [StartPage] [EndPage] [Dpi]
    """
    FileHandle.standardError.write(Data((Usage + "\n").utf8))
}

func PageStatus(Text: String) -> (Chars: Int, Status: String) {
    let Chars = Text.unicodeScalars.filter {
        !CharacterSet.whitespacesAndNewlines.contains($0)
    }.count
    if Chars < 80 {
        return (Chars, "Image")
    }
    let ReplacementCount = Text.filter { $0 == "\u{FFFD}" }.count
    if Double(ReplacementCount) / Double(Chars) > 0.05 {
        return (Chars, "Garbled")
    }
    var Counts: [Character: Int] = [:]
    for Char in Text where !Char.isWhitespace {
        Counts[Char, default: 0] += 1
    }
    if let MaxCount = Counts.values.max(), Chars > 200, Double(MaxCount) / Double(Chars) > 0.50 {
        return (Chars, "Garbled")
    }
    return (Chars, "Text")
}

func CheckPdf(Document: PDFDocument, StartPage: Int, EndPage: Int) {
    print("Page\tChars\tStatus")
    for PageNumber in StartPage...EndPage {
        guard let Page = Document.page(at: PageNumber - 1) else { continue }
        let Text = Page.string ?? ""
        let Result = PageStatus(Text: Text)
        print("\(PageNumber)\t\(Result.Chars)\t\(Result.Status)")
    }
}

func ExtractText(Document: PDFDocument, StartPage: Int, EndPage: Int) {
    for PageNumber in StartPage...EndPage {
        guard let Page = Document.page(at: PageNumber - 1) else { continue }
        print("===== PAGE \(PageNumber) =====")
        print(Page.string ?? "")
    }
}

func RenderPages(Document: PDFDocument, OutDir: String, StartPage: Int, EndPage: Int, Dpi: Double) throws {
    let OutputDirectory = URL(fileURLWithPath: OutDir)
    try FileManager.default.createDirectory(
        at: OutputDirectory,
        withIntermediateDirectories: true,
        attributes: nil
    )
    for PageNumber in StartPage...EndPage {
        guard let Page = Document.page(at: PageNumber - 1) else { continue }
        let Bounds = Page.bounds(for: .mediaBox)
        let Scale = Dpi / 72.0
        let Width = max(1, Int(Bounds.width * Scale))
        let Height = max(1, Int(Bounds.height * Scale))
        let Thumbnail = Page.thumbnail(
            of: NSSize(width: CGFloat(Width), height: CGFloat(Height)),
            for: .mediaBox
        )
        guard let Tiff = Thumbnail.tiffRepresentation,
              let Rep = NSBitmapImageRep(data: Tiff),
              let Png = Rep.representation(using: .png, properties: [:]) else {
            FileHandle.standardError.write(Data("cannot render page \(PageNumber)\n".utf8))
            continue
        }
        let FileName = String(format: "Page-%03d.png", PageNumber)
        let OutputPath = OutputDirectory.appendingPathComponent(FileName)
        try Png.write(to: OutputPath)
        print("\(PageNumber)\t\(OutputPath.path)")
    }
}

func Main() {
    let Arguments = CommandLine.arguments
    guard Arguments.count >= 3 else {
        PrintUsage()
        exit(2)
    }
    let Command = Arguments[1]
    let PdfPath = Arguments[2]
    guard let Document = PDFDocument(url: URL(fileURLWithPath: PdfPath)) else {
        FileHandle.standardError.write(Data("cannot open PDF: \(PdfPath)\n".utf8))
        exit(1)
    }
    let PageCount = Document.pageCount
    var StartPage = 1
    var EndPage = PageCount
    var Dpi = 150.0
    var OutDir = ""

    if Command == "render" {
        guard Arguments.count >= 4 else {
            PrintUsage()
            exit(2)
        }
        OutDir = Arguments[3]
        if Arguments.count >= 5, let Value = Int(Arguments[4]) {
            StartPage = max(1, Value)
        }
        if Arguments.count >= 6, let Value = Int(Arguments[5]) {
            EndPage = min(PageCount, Value)
        }
        if Arguments.count >= 7, let Value = Double(Arguments[6]) {
            Dpi = Value
        }
    } else {
        if Arguments.count >= 4, let Value = Int(Arguments[3]) {
            StartPage = max(1, Value)
        }
        if Arguments.count >= 5, let Value = Int(Arguments[4]) {
            EndPage = min(PageCount, Value)
        }
    }

    if StartPage > EndPage {
        FileHandle.standardError.write(
            Data("invalid page range: \(StartPage)-\(EndPage), total \(PageCount)\n".utf8)
        )
        exit(2)
    }

    switch Command {
    case "check":
        CheckPdf(Document: Document, StartPage: StartPage, EndPage: EndPage)
    case "extract":
        ExtractText(Document: Document, StartPage: StartPage, EndPage: EndPage)
    case "render":
        do {
            try RenderPages(
                Document: Document,
                OutDir: OutDir,
                StartPage: StartPage,
                EndPage: EndPage,
                Dpi: Dpi
            )
        } catch let Error {
            FileHandle.standardError.write(Data("render failed: \(Error)\n".utf8))
            exit(1)
        }
    default:
        PrintUsage()
        exit(2)
    }
}

Main()
