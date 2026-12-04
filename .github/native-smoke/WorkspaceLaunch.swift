import AppKit
import CoreGraphics
import Foundation

let requested = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let storage = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
let report = URL(fileURLWithPath: CommandLine.arguments[3])
let control = CommandLine.arguments[4] == "control"
var evidence: [String: Any] = ["requestedBundle": requested.lastPathComponent, "started": Date().timeIntervalSince1970]
func persist() throws {
    let json = try JSONSerialization.data(withJSONObject: evidence, options: [.prettyPrinted, .sortedKeys])
    try json.write(to: report, options: [.atomic])
}
func tick() {
    RunLoop.current.run(until: Date().addingTimeInterval(0.1))
}
func actualURL(_ url: URL?) -> String? {
    return url?.resolvingSymlinksInPath().standardizedFileURL.path
}
func visibleSize(_ pid: pid_t) -> [Int]? {
    let filter: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
    guard let windows = CGWindowListCopyWindowInfo(filter, kCGNullWindowID) as? [[String: Any]] else { return nil }
    for window in windows {
        guard (window[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid,
              (window[kCGWindowLayer as String] as? NSNumber)?.intValue == 0,
              let box = window[kCGWindowBounds as String] as? [String: Any],
              let width = (box["Width"] as? NSNumber)?.intValue,
              let height = (box["Height"] as? NSNumber)?.intValue,
              width >= 160, height >= 120 else { continue }
        return [width, height]
    }
    return nil
}
try persist()
let options = NSWorkspace.OpenConfiguration()
options.createsNewApplicationInstance = true
options.activates = true
options.addsToRecentItems = false
if !control {
    options.arguments = ["--user-data-dir=" + storage.appendingPathComponent("user-data").path]
    options.environment = [
        "ZYLCH_HOME": storage.appendingPathComponent("engine-profile").path,
        "ELECTRON_ENABLE_LOGGING": "true",
        "ELECTRON_LOG_FILE": storage.appendingPathComponent("electron.log").path,
    ]
}
var launched: NSRunningApplication?
var finished = false
NSWorkspace.shared.openApplication(at: requested, configuration: options) { app, error in
    DispatchQueue.main.async {
        launched = app
        if let failure = error as NSError? {
            let known = ["NSOSStatusErrorDomain", "RBSRequestErrorDomain", "FBSOpenApplicationServiceErrorDomain",
                         "NSCocoaErrorDomain", "NSPOSIXErrorDomain", "NSMachErrorDomain", "NSURLErrorDomain"]
            var chain: [[String: Any]] = []
            var next: NSError? = failure
            while let item = next, chain.count < 5 {
                chain.append(["domain": known.contains(item.domain) ? item.domain : "other", "code": item.code])
                next = item.userInfo[NSUnderlyingErrorKey] as? NSError
            }
            evidence["launchErrors"] = chain
        }
        finished = true
    }
}
let waitForLaunch = Date().addingTimeInterval(40)
while !finished && Date() < waitForLaunch { tick() }
evidence["launchReturned"] = finished
guard let app = launched else { try persist(); exit(3) }
let pid = app.processIdentifier
let expectedExecutable = Bundle(url: requested)?.executableURL
let bound = actualURL(app.bundleURL) == actualURL(requested)
    && expectedExecutable != nil && actualURL(app.executableURL) == actualURL(expectedExecutable)
evidence["pid"] = pid
evidence["bundleURLMatches"] = actualURL(app.bundleURL) == actualURL(requested)
evidence["executableURLMatches"] = expectedExecutable != nil && actualURL(app.executableURL) == actualURL(expectedExecutable)
try persist()
guard bound, pid > 0 else { exit(4) }
let waitForWindow = Date().addingTimeInterval(45)
var stableSince: Date?
while !app.isTerminated && Date() < waitForWindow {
    if let frame = visibleSize(pid) {
        evidence["windowSize"] = frame
        if stableSince == nil { stableSince = Date() }
        if Date().timeIntervalSince(stableSince!) >= 2 { break }
    } else {
        stableSince = nil
    }
    tick()
}
let stable = !app.isTerminated && stableSince.map { Date().timeIntervalSince($0) >= 2 } == true && visibleSize(pid) != nil
evidence["terminatedBeforeCleanup"] = app.isTerminated
evidence["stableVisibleWindow"] = stable
try persist()
if !app.isTerminated { _ = app.terminate() }
exit(stable ? 0 : 5)
