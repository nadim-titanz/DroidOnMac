// Draws the app icon PNG: swift icon.swift out.png
import Cocoa

let size: CGFloat = 1024
let img = NSImage(size: NSSize(width: size, height: size))
img.lockFocus()
let ctx = NSGraphicsContext.current!.cgContext

// background squircle
let bg = NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 185, yRadius: 185)
NSGradient(starting: NSColor(white: 0.16, alpha: 1), ending: NSColor(white: 0.05, alpha: 1))!.draw(in: bg, angle: -90)

// dot-matrix grid
NSColor(white: 1, alpha: 0.06).setFill()
stride(from: 160.0, through: 870.0, by: 44.0).forEach { x in
    stride(from: 160.0, through: 870.0, by: 44.0).forEach { y in
        NSBezierPath(ovalIn: NSRect(x: x, y: y, width: 9, height: 9)).fill()
    }
}

// phone outline
let phone = NSBezierPath(roundedRect: NSRect(x: 330, y: 215, width: 330, height: 600), xRadius: 58, yRadius: 58)
phone.lineWidth = 30
NSColor.white.setStroke()
phone.stroke()

// document inside phone
let doc = NSBezierPath()
doc.move(to: NSPoint(x: 410, y: 330)); doc.line(to: NSPoint(x: 410, y: 640))
doc.line(to: NSPoint(x: 530, y: 640)); doc.line(to: NSPoint(x: 580, y: 590))
doc.line(to: NSPoint(x: 580, y: 330)); doc.close()
NSColor.white.setFill(); doc.fill()
NSColor(white: 0.1, alpha: 1).setFill()
for (i, w) in [120.0, 120.0, 80.0].enumerated() {
    NSBezierPath(roundedRect: NSRect(x: 435, y: 540 - Double(i) * 50, width: w, height: 16), xRadius: 8, yRadius: 8).fill()
}

// red dot (wireless)
NSColor(red: 0.84, green: 0.10, blue: 0.13, alpha: 1).setFill()
NSBezierPath(ovalIn: NSRect(x: 660, y: 640, width: 150, height: 150)).fill()
ctx.setLineCap(.round)

img.unlockFocus()
let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
