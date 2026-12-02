// DroidOnMac — native Mac window around the local droidonmac.py server.
import Cocoa
import WebKit

let PORT = 8765
let BASE = URL(string: "http://127.0.0.1:\(PORT)/")!

final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    var extraWindows: [NSWindow] = []

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenu()
        let cfg = WKWebViewConfiguration()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        web = WKWebView(frame: .zero, configuration: cfg)
        web.uiDelegate = self
        web.navigationDelegate = self
        web.loadHTMLString(
            "<body style='font:15px -apple-system;color:#888;background:#111;display:flex;align-items:center;justify-content:center;height:90vh'>Starting…</body>",
            baseURL: nil)

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1150, height: 740),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "DroidOnMac"
        window.contentView = web
        window.minSize = NSSize(width: 640, height: 420)
        window.setFrameAutosaveName("DroidOnMacMain")
        if !window.setFrameUsingName("DroidOnMacMain") { window.center() }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        let toolDirs = ["/opt/homebrew/bin", "/usr/local/bin", "\(NSHomeDirectory())/Library/Android/sdk/platform-tools"]
        let hasAdb = toolDirs.contains { FileManager.default.isExecutableFile(atPath: "\($0)/adb") }
        if !hasAdb {
            needTools()
            return
        }

        DispatchQueue.global().async {
            if !self.ping() { self.startServer() }
            for _ in 0..<60 {
                if self.ping() {
                    DispatchQueue.main.async { self.web.load(URLRequest(url: BASE)) }
                    return
                }
                Thread.sleep(forTimeInterval: 0.25)
            }
            DispatchQueue.main.async { self.fail("The background service didn't start. Details are in ~/Library/Logs/DroidOnMac.log") }
        }
    }

    func ping() -> Bool {
        var ok = false
        let sem = DispatchSemaphore(value: 0)
        var req = URLRequest(url: BASE.appendingPathComponent("api/ping"))
        req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            ok = (resp as? HTTPURLResponse)?.statusCode == 200
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 2)
        return ok
    }

    func startServer() {
        let res = Bundle.main.resourcePath!
        let python = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
            .first { FileManager.default.isExecutableFile(atPath: $0) } ?? "/usr/bin/python3"
        let p = Process()
        p.executableURL = URL(fileURLWithPath: python)
        p.arguments = ["\(res)/droidonmac.py", "--no-browser"]
        var env = ProcessInfo.processInfo.environment
        let home = NSHomeDirectory()
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:\(home)/Library/Android/sdk/platform-tools:/usr/bin:/bin:/usr/sbin:/sbin"
        p.environment = env
        let logDir = "\(home)/Library/Logs"
        try? FileManager.default.createDirectory(atPath: logDir, withIntermediateDirectories: true)
        let log = "\(logDir)/DroidOnMac.log"
        FileManager.default.createFile(atPath: log, contents: nil)
        if let h = FileHandle(forWritingAtPath: log) { p.standardOutput = h; p.standardError = h }
        do { try p.run(); server = p } catch { DispatchQueue.main.async { self.fail("Couldn't start Python: \(error.localizedDescription)") } }
    }

    func needTools() {
        let cmd = "brew install android-platform-tools scrcpy"
        let a = NSAlert()
        a.messageText = "DroidOnMac needs adb to talk to your phone"
        a.informativeText = "Install it once with Homebrew (https://brew.sh). Open Terminal and run:\n\n\(cmd)\n\nscrcpy is only needed for screen mirroring. Then open DroidOnMac again."
        a.addButton(withTitle: "Copy command & Quit")
        a.addButton(withTitle: "Open brew.sh")
        a.addButton(withTitle: "Quit")
        switch a.runModal() {
        case .alertFirstButtonReturn:
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(cmd, forType: .string)
        case .alertSecondButtonReturn:
            NSWorkspace.shared.open(URL(string: "https://brew.sh")!)
        default: break
        }
        NSApp.terminate(nil)
    }

    func fail(_ msg: String) {
        let a = NSAlert()
        a.messageText = "DroidOnMac couldn't start"
        a.informativeText = msg
        a.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ n: Notification) {
        if let p = server, p.isRunning { p.terminate() }
    }

    // window.open(...) → open the file (PDF etc.) in its own window
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        let child = WKWebView(frame: .zero, configuration: configuration)
        child.uiDelegate = self
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 1000),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        let path = URLComponents(url: action.request.url ?? BASE, resolvingAgainstBaseURL: false)?
            .queryItems?.first { $0.name == "path" }?.value ?? "File"
        w.title = (path as NSString).lastPathComponent
        w.contentView = child
        w.isReleasedWhenClosed = false
        w.setFrameAutosaveName("DroidOnMacViewer")
        if !w.setFrameUsingName("DroidOnMacViewer") { w.center() }
        w.makeKeyAndOrderFront(nil)
        extraWindows.append(w)
        NotificationCenter.default.addObserver(forName: NSWindow.willCloseNotification, object: w, queue: .main) { [weak self] _ in
            self?.extraWindows.removeAll { $0 === w }
        }
        return child
    }

    func webViewDidClose(_ webView: WKWebView) { webView.window?.close() }

    // <input type=file> for Upload
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel()
        p.allowsMultipleSelection = parameters.allowsMultipleSelection
        p.canChooseDirectories = false
        p.begin { completionHandler($0 == .OK ? p.urls : nil) }
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = message; a.runModal(); completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = message
        a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    // Menus: Quit, Edit (copy/paste in the filter box), Reload, Window
    func buildMenu() {
        let main = NSMenu()
        func sub(_ title: String, _ items: [NSMenuItem]) {
            let m = NSMenu(title: title); items.forEach(m.addItem)
            let it = NSMenuItem(); it.submenu = m; main.addItem(it)
        }
        func item(_ t: String, _ s: Selector?, _ k: String, _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: s, keyEquivalent: k); i.keyEquivalentModifierMask = mods; return i
        }
        sub("DroidOnMac", [
            item("Hide DroidOnMac", #selector(NSApplication.hide(_:)), "h"),
            .separator(),
            item("Quit DroidOnMac", #selector(NSApplication.terminate(_:)), "q"),
        ])
        sub("Edit", [
            item("Undo", Selector(("undo:")), "z"),
            item("Redo", Selector(("redo:")), "z", [.command, .shift]),
            .separator(),
            item("Cut", #selector(NSText.cut(_:)), "x"),
            item("Copy", #selector(NSText.copy(_:)), "c"),
            item("Paste", #selector(NSText.paste(_:)), "v"),
            item("Select All", #selector(NSText.selectAll(_:)), "a"),
        ])
        let reload = item("Reload", #selector(reloadPage), "r"); reload.target = self
        sub("View", [reload])
        sub("Window", [
            item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
            item("Close", #selector(NSWindow.performClose(_:)), "w"),
        ])
        NSApp.mainMenu = main
    }

    @objc func reloadPage() { web.load(URLRequest(url: BASE)) }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
