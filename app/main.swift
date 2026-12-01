// NEO — 로컬 작업 앱의 네이티브 macOS 껍데기
// WKWebView로 http://localhost:8787 화면을 띄우고, 실행할 때 서버를 켜고 종료할 때 끈다.
import Cocoa
import WebKit
import CoreLocation

let PORT = 8787
let HOME = FileManager.default.homeDirectoryForCurrentUser.path
// 배포판: NEO.app/Contents/Resources/neo (코드) + Resources/python (내장 파이썬), 데이터는 ~/Library/Application Support/NEO
// 개발판: ~/local-claude 그대로
let RES = Bundle.main.resourcePath ?? ""
let IS_BUNDLED = FileManager.default.fileExists(atPath: "\(RES)/neo/server.py")
let APPDIR = IS_BUNDLED ? "\(RES)/neo" : "\(HOME)/local-claude"
let PYTHON = (IS_BUNDLED && FileManager.default.fileExists(atPath: "\(RES)/python/bin/python3")) ? "\(RES)/python/bin/python3" : "/usr/bin/python3"
let DATADIR: String = {
    if !IS_BUNDLED { return APPDIR }
    let d = "\(HOME)/Library/Application Support/NEO"
    try? FileManager.default.createDirectory(atPath: d, withIntermediateDirectories: true)
    return d
}()
// 자동 업데이트로 받아 둔 새 버전 코드(데이터 폴더/app_versions/<버전>)가 설치된 것보다 새로우면 그것을 쓴다
func verTuple(_ dir: String) -> [Int] {
    let t = (try? String(contentsOfFile: "\(dir)/VERSION", encoding: .utf8)) ?? "0"
    return t.split(whereSeparator: { !$0.isNumber }).prefix(3).compactMap { Int($0) }
}
let CODEDIR: String = {
    guard IS_BUNDLED,
          let cur = try? String(contentsOfFile: "\(DATADIR)/app_versions/current", encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines), !cur.isEmpty else { return APPDIR }
    let d = "\(DATADIR)/app_versions/\(cur)"
    if FileManager.default.fileExists(atPath: "\(d)/server.py") && verTuple(d).lexicographicallyPrecedes(verTuple(APPDIR)) == false
        && verTuple(d) != verTuple(APPDIR) { return d }
    return APPDIR
}()
let URL_STR = "http://localhost:\(PORT)/"
let SPLASH_HTML = #"""
<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#fff;font-family:-apple-system,"Segoe UI",sans-serif;overflow:hidden}
@media (prefers-color-scheme:dark){html,body{background:#1C1C1E}.t{color:#98989D}}
.w{position:absolute;inset:0;background:radial-gradient(60% 50% at 50% 50%,rgba(124,108,255,.16),transparent 70%)}
.o{position:absolute;left:50%;top:50%;width:96px;height:96px;margin:-48px;border-radius:50%;background:radial-gradient(circle at 35% 30%,#fff 0,#C9C2FF 18%,#7C6CFF 52%,#3B33C8 100%);box-shadow:0 0 40px rgba(124,108,255,.55);animation:b 2.4s ease-in-out infinite}
@keyframes b{50%{transform:scale(1.05);filter:brightness(1.2)}}
svg{position:absolute;left:50%;top:50%;width:200px;height:200px;margin:-100px;transform:rotate(-90deg)}
.k{fill:none;stroke:rgba(128,128,128,.18);stroke-width:3}.r{fill:none;stroke:url(#g);stroke-width:4;stroke-linecap:round;stroke-dasharray:100;stroke-dashoffset:100}
.s{position:absolute;left:50%;top:50%;width:9px;height:9px;margin:-4.5px;border-radius:50%;background:var(--c);box-shadow:0 0 10px var(--c);animation:p var(--d) linear infinite}
@keyframes p{from{transform:rotate(var(--o)) translateX(118px)}to{transform:rotate(calc(var(--o) + 360deg)) translateX(118px)}}
.i{position:absolute;left:0;right:0;top:calc(50% + 122px);text-align:center}
.n{font:700 30px/1 -apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums;color:#7C6CFF}.n small{font-size:15px}
.t{margin-top:8px;font-size:12.5px;color:#6E6E73}
</style></head><body><div class="w"></div>
<svg viewBox="0 0 200 200"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7C6CFF"/><stop offset=".55" stop-color="#FF6FB5"/><stop offset="1" stop-color="#40C8E0"/></linearGradient></defs><circle class="k" cx="100" cy="100" r="92"/><circle class="r" id="r" cx="100" cy="100" r="92" pathLength="100"/></svg>
<i class="s" style="--c:#D97757;--d:2.4s;--o:0deg"></i><i class="s" style="--c:#10A37F;--d:3.1s;--o:120deg"></i><i class="s" style="--c:#4C8DF6;--d:3.9s;--o:240deg"></i>
<div class="o"></div><div class="i"><div class="n"><b id="n">0</b><small>%</small></div><div class="t" id="t">NEO를 깨우는 중</div></div>
<script>var T=3,v=0,t0=Date.now();function P(x,l){T=x;if(l)document.getElementById('t').textContent=l;}
(function f(){var g=Math.min(T+6,T+(Date.now()-t0)/1500);v+=(g-v)*.06;document.getElementById('n').textContent=Math.floor(v);document.getElementById('r').style.strokeDashoffset=100-v;requestAnimationFrame(f);})();</script>
</body></html>
"""#

final class AppDelegate: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate, CLLocationManagerDelegate {
    let geo = CLLocationManager()
    var lastSent: (CLLocation, Date)?
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    var splash: NSTextField!

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenu()
        // ---- 창: 제목 막대를 투명하게 하고 내용이 위까지 차도록 (메모 앱 스타일)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1240, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                          backing: .buffered, defer: false)
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.title = "NEO"
        window.minSize = NSSize(width: 760, height: 520)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.backgroundColor = .windowBackgroundColor
        window.center()
        window.setFrameAutosaveName("NEOMain")

        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "studio")
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        web = WKWebView(frame: .zero, configuration: cfg)
        web.uiDelegate = self
        web.navigationDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        web.allowsMagnification = true
        window.contentView = web

        splash = NSTextField(labelWithString: "준비하는 중…")
        splash.textColor = .secondaryLabelColor
        splash.font = .systemFont(ofSize: 13)
        splash.translatesAutoresizingMaskIntoConstraints = false
        web.addSubview(splash); splash.isHidden = true
        NSLayoutConstraint.activate([splash.centerXAnchor.constraint(equalTo: web.centerXAnchor),
                                     splash.centerYAnchor.constraint(equalTo: web.centerYAnchor)])
        window.makeKeyAndOrderFront(nil)
        layoutTrafficLights()
        NSApp.activate(ignoringOtherApps: true)

        web.loadHTMLString(SPLASH_HTML, baseURL: nil)       // 서버가 켜지는 동안에도 진행률 애니메이션
        let step: (Int, String) -> Void = { p, l in DispatchQueue.main.async { self.web.evaluateJavaScript("P(\(p),'\(l)')", completionHandler: nil) } }
        DispatchQueue.global().async {
            step(8, "로컬 AI 엔진 확인 중")
            self.ensureOllama()
            step(18, "NEO 서버 시작 중")
            self.ensureServer()
            step(30, "화면 여는 중")
            DispatchQueue.main.async { self.web.load(URLRequest(url: URL(string: URL_STR + "?b=30")!)); self.startLocation() }
        }
    }

    // ---------------------------------------------------------------- 위치 (맥 위치 서비스)
    // 와이파이 기반이라 IP 위치보다 훨씬 정확하다(보통 동네 수준). 처음 한 번 macOS가 허용 여부를 묻는다.
    func startLocation() {
        geo.delegate = self
        geo.desiredAccuracy = kCLLocationAccuracyHundredMeters
        geo.distanceFilter = 300
        if geo.authorizationStatus == .notDetermined { geo.requestWhenInUseAuthorization() }
        geo.startUpdatingLocation()
        // 30분마다 한 번 더 확인 (이동했을 때)
        Timer.scheduledTimer(withTimeInterval: 1800, repeats: true) { [weak self] _ in self?.geo.requestLocation() }
    }

    func locationManagerDidChangeAuthorization(_ m: CLLocationManager) {
        if m.authorizationStatus == .authorized || m.authorizationStatus == .authorizedAlways { m.startUpdatingLocation() }
    }

    func locationManager(_ m: CLLocationManager, didFailWithError e: Error) {}

    func locationManager(_ m: CLLocationManager, didUpdateLocations locs: [CLLocation]) {
        guard let loc = locs.last, loc.horizontalAccuracy >= 0 else { return }
        if let (prev, t) = lastSent, loc.distance(from: prev) < 300, Date().timeIntervalSince(t) < 1500 { return }
        lastSent = (loc, Date())
        CLGeocoder().reverseGeocodeLocation(loc, preferredLocale: Locale(identifier: "ko_KR")) { marks, _ in
            let p = marks?.first
            let body: [String: Any] = [
                "lat": loc.coordinate.latitude, "lon": loc.coordinate.longitude, "acc": Int(loc.horizontalAccuracy),
                "city": p?.locality ?? "", "district": p?.subLocality ?? "",
                "region": p?.administrativeArea ?? "", "country": p?.country ?? ""]
            var req = URLRequest(url: URL(string: URL_STR + "api/geo")!)
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try? JSONSerialization.data(withJSONObject: body)
            URLSession.shared.dataTask(with: req).resume()
        }
    }

    // ---------------------------------------------------------------- 백엔드
    func alive(_ url: String) -> Bool {
        guard let u = URL(string: url) else { return false }
        var ok = false
        let sem = DispatchSemaphore(value: 0)
        var req = URLRequest(url: u); req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { _, r, _ in
            ok = (r as? HTTPURLResponse)?.statusCode == 200; sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 2)
        return ok
    }

    func run(_ path: String, _ args: [String]) {
        let p = Process(); p.executableURL = URL(fileURLWithPath: path); p.arguments = args
        try? p.run(); p.waitUntilExit()
    }

    func ensureOllama() {
        if alive("http://localhost:11434/api/version") { return }
        for brew in ["/opt/homebrew/bin/brew", "/usr/local/bin/brew"] where FileManager.default.fileExists(atPath: brew) {
            run(brew, ["services", "start", "ollama"]); break
        }
        for _ in 0..<20 { if alive("http://localhost:11434/api/version") { return }; Thread.sleep(forTimeInterval: 0.5) }
    }

    // 떠 있는 서버의 버전 (옛 서버는 /api/version 이 없어서 [0])
    func runningVersion() -> [Int] {
        guard let u = URL(string: "http://localhost:\(PORT)/api/version") else { return [0] }
        var v: [Int] = [0]
        let sem = DispatchSemaphore(value: 0)
        var req = URLRequest(url: u); req.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: req) { d, r, _ in
            if (r as? HTTPURLResponse)?.statusCode == 200, let d = d,
               let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any], let s = j["version"] as? String {
                v = s.split(whereSeparator: { !$0.isNumber }).prefix(3).compactMap { Int($0) }
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 2.5)
        return v
    }

    func ensureServer() {
        if alive("http://localhost:\(PORT)/api/status") {
            if runningVersion().lexicographicallyPrecedes(verTuple(CODEDIR)) {   // 업데이트 뒤 남아 있는 옛 서버를 끈다
                run("/bin/sh", ["-c", "kill $(/usr/sbin/lsof -tiTCP:\(PORT) -sTCP:LISTEN) 2>/dev/null"])
                for _ in 0..<20 { if !alive("http://localhost:\(PORT)/api/status") { break }; Thread.sleep(forTimeInterval: 0.25) }
            } else { return }
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: PYTHON)
        p.arguments = ["\(CODEDIR)/server.py"]
        p.currentDirectoryURL = URL(fileURLWithPath: CODEDIR)
        var env = ProcessInfo.processInfo.environment
        env["OLLAMA_CONTEXT_LENGTH"] = env["OLLAMA_CONTEXT_LENGTH"] ?? "32768"
        env["NEO_DATA"] = DATADIR
        if IS_BUNDLED {   // AI가 실행하는 python 도 내장 파이썬(PPT·PDF 라이브러리 포함)을 쓰게
            let pybin = (PYTHON as NSString).deletingLastPathComponent
            env["PATH"] = "\(pybin):\(HOME)/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        }
        p.environment = env
        let log = "\(DATADIR)/server.log"
        FileManager.default.createFile(atPath: log, contents: nil)
        if let h = FileHandle(forWritingAtPath: log) { p.standardOutput = h; p.standardError = h }
        try? p.run()
        server = p
        for _ in 0..<40 { if alive("http://localhost:\(PORT)/api/status") { return }; Thread.sleep(forTimeInterval: 0.25) }
    }

    // 신호등 버튼을 화면 상단 52px 막대 가운데에 맞춤
    func layoutTrafficLights() {
        guard !window.styleMask.contains(.fullScreen),
              let close = window.standardWindowButton(.closeButton),
              let container = close.superview?.superview else { return }
        let h: CGFloat = 52
        container.frame = NSRect(x: 0, y: window.frame.height - h, width: window.frame.width, height: h)
        close.superview?.frame = container.bounds
        for (i, t) in [NSWindow.ButtonType.closeButton, .miniaturizeButton, .zoomButton].enumerated() {
            if let b = window.standardWindowButton(t) {
                b.setFrameOrigin(NSPoint(x: 18 + CGFloat(i) * 20, y: (h - b.frame.height) / 2))
            }
        }
    }
    func windowDidResize(_ n: Notification) { layoutTrafficLights() }
    func windowDidExitFullScreen(_ n: Notification) { layoutTrafficLights() }
    func windowDidBecomeKey(_ n: Notification) { layoutTrafficLights() }

    func applicationWillTerminate(_ n: Notification) {
        guard let s = server else { return }
        s.terminate()      // 앱 안에서 업데이트해 새로 뜬 서버도 함께 끈다
        run("/bin/sh", ["-c", "kill $(/usr/sbin/lsof -tiTCP:\(PORT) -sTCP:LISTEN) 2>/dev/null"])
    }
    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows f: Bool) -> Bool {
        if !f { window.makeKeyAndOrderFront(nil) }; return true
    }

    // ---------------------------------------------------------------- 웹 → 네이티브 메시지
    func userContentController(_ c: WKUserContentController, didReceive msg: WKScriptMessage) {
        guard let d = msg.body as? [String: Any], let type = d["type"] as? String else { return }
        switch type {
        case "drag":
            if let e = NSApp.currentEvent { window.performDrag(with: e) }
        case "zoom":
            window.zoom(nil)
        case "pickFolder":
            pickFolder()
        case "copy":
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(d["text"] as? String ?? "", forType: .string)
        case "download":
            guard let s = d["url"] as? String, let u = URL(string: s) else { return }
            let name = d["name"] as? String ?? u.lastPathComponent
            URLSession.shared.downloadTask(with: u) { tmp, _, _ in
                guard let tmp = tmp else { return }
                let dl = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
                var dest = dl.appendingPathComponent(name)
                let base = (name as NSString).deletingPathExtension, ext = (name as NSString).pathExtension
                var i = 2
                while FileManager.default.fileExists(atPath: dest.path) {
                    dest = dl.appendingPathComponent("\(base) \(i)" + (ext.isEmpty ? "" : ".\(ext)")); i += 1
                }
                try? FileManager.default.moveItem(at: tmp, to: dest)
                DispatchQueue.main.async { NSWorkspace.shared.activateFileViewerSelecting([dest]) }
            }.resume()
        default: break
        }
    }

    // ---------------------------------------------------------------- 웹뷰 기본 동작
    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { splash.isHidden = true }
    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) { retryLoad() }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { retryLoad() }
    func retryLoad() {
        splash.stringValue = "다시 연결하는 중…"; splash.isHidden = false
        DispatchQueue.global().async {
            self.ensureServer()
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.web.load(URLRequest(url: URL(string: URL_STR)!)) }
        }
    }
    // 바깥 링크는 기본 브라우저로
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler h: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = a.request.url, u.host != "localhost", u.scheme?.hasPrefix("http") == true, a.navigationType == .linkActivated {
            NSWorkspace.shared.open(u); h(.cancel); return
        }
        h(.allow)
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url { NSWorkspace.shared.open(u) }; return nil
    }
    // 파일 선택 창
    func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler h: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel(); panel.allowsMultipleSelection = p.allowsMultipleSelection; panel.canChooseDirectories = false
        panel.beginSheetModal(for: window) { r in h(r == .OK ? panel.urls : nil) }
    }
    // alert / confirm
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler h: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "확인")
        a.beginSheetModal(for: window) { _ in h() }
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler h: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "확인"); a.addButton(withTitle: "취소")
        a.beginSheetModal(for: window) { r in h(r == .alertFirstButtonReturn) }
    }

    // ---------------------------------------------------------------- 메뉴
    @objc func newChat() { web.evaluateJavaScript("window.studio && window.studio.newChat()") }
    // 작업 폴더 고르기 → 웹 화면에 경로 전달
    @objc func pickFolder() {
        let p = NSOpenPanel()
        p.canChooseDirectories = true; p.canChooseFiles = false; p.allowsMultipleSelection = false
        p.canCreateDirectories = true
        p.prompt = "이 폴더에서 작업"
        p.message = "NEO가 읽고 고치고 새 파일을 만들 폴더를 고르세요."
        p.directoryURL = URL(fileURLWithPath: "\(HOME)/Desktop")
        p.beginSheetModal(for: window) { r in
            guard r == .OK, let u = p.url,
                  let js = try? JSONSerialization.data(withJSONObject: [u.path]),
                  let arr = String(data: js, encoding: .utf8) else { return }
            self.web.evaluateJavaScript("window.studio && window.studio.setFolder(\(arr)[0])")
        }
    }
    @objc func reloadPage() { web.reload() }
    @objc func openFolder() { NSWorkspace.shared.open(URL(fileURLWithPath: "\(DATADIR)/workspace")) }

    func buildMenu() {
        let main = NSMenu()
        func item(_ t: String, _ s: Selector?, _ k: String, _ m: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: s, keyEquivalent: k); i.keyEquivalentModifierMask = m; return i
        }
        let appM = NSMenu()
        appM.addItem(item("NEO 정보", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""))
        appM.addItem(.separator())
        appM.addItem(item("NEO 가리기", #selector(NSApplication.hide(_:)), "h"))
        appM.addItem(item("기타 가리기", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]))
        appM.addItem(.separator())
        appM.addItem(item("NEO 종료", #selector(NSApplication.terminate(_:)), "q"))
        let fileM = NSMenu(title: "파일")
        let n = item("새 기록", #selector(newChat), "n"); n.target = self; fileM.addItem(n)
        let pf = item("작업 폴더 선택…", #selector(pickFolder), "o", [.command, .shift]); pf.target = self; fileM.addItem(pf)
        let o = item("만든 파일 폴더 열기", #selector(openFolder), "o", [.command, .option]); o.target = self; fileM.addItem(o)
        fileM.addItem(.separator())
        fileM.addItem(item("창 닫기", #selector(NSWindow.performClose(_:)), "w"))
        let editM = NSMenu(title: "편집")
        editM.addItem(item("실행 취소", Selector(("undo:")), "z"))
        editM.addItem(item("실행 복귀", Selector(("redo:")), "z", [.command, .shift]))
        editM.addItem(.separator())
        editM.addItem(item("오려두기", #selector(NSText.cut(_:)), "x"))
        editM.addItem(item("복사하기", #selector(NSText.copy(_:)), "c"))
        editM.addItem(item("붙여넣기", #selector(NSText.paste(_:)), "v"))
        editM.addItem(item("전체 선택", #selector(NSText.selectAll(_:)), "a"))
        let viewM = NSMenu(title: "보기")
        let r = item("새로 고침", #selector(reloadPage), "r"); r.target = self; viewM.addItem(r)
        viewM.addItem(item("전체 화면", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]))
        let winM = NSMenu(title: "윈도우")
        winM.addItem(item("최소화", #selector(NSWindow.performMiniaturize(_:)), "m"))
        winM.addItem(item("확대/축소", #selector(NSWindow.performZoom(_:)), ""))
        for (t, m) in [("NEO", appM), ("파일", fileM), ("편집", editM), ("보기", viewM), ("윈도우", winM)] {
            let top = NSMenuItem(title: t, action: nil, keyEquivalent: ""); top.submenu = m; main.addItem(top)
        }
        NSApp.mainMenu = main
        NSApp.windowsMenu = winM
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
