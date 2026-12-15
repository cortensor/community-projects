import Cocoa
import WebKit
let app = NSApplication.shared
let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let web = WKWebView(frame:NSRect(x:0,y:0,width:1280,height:870),configuration:config)
let window = NSWindow(contentRect:web.frame, styleMask:.borderless, backing:.buffered, defer:false)
window.contentView = web
func check(_ code:String,_ next:@escaping ()->Void) {
 web.evaluateJavaScript(code){ value,error in
  guard value as? Bool == true else {fatalError("\(code) \(String(describing:error))")}
  next()
 }
}
func shot(_ name:String,_ next:@escaping ()->Void){
 DispatchQueue.main.asyncAfter(deadline:.now()+0.3){
 check("innerWidth === \(Int(web.bounds.width)) && document.documentElement.scrollWidth<=innerWidth"){
 web.takeSnapshot(with:nil){ pic,err in
 let bitmap = NSBitmapImageRep(data:pic!.tiffRepresentation!)!
 try! bitmap.representation(using:.png,properties:[:])!.write(to:root.appendingPathComponent("qa/"+name+".png"))
 next()
 }
 }
 }
}
class Runner:NSObject,WKNavigationDelegate{
 func webView(_ view:WKWebView,didFinish navigation:WKNavigation!){
 check("first===2 && checks[2].expected==='2400' && checks[3].local && !checks[3].same"){
 shot("desktop"){
 web.setFrameSize(NSSize(width:390,height:950))
 shot("narrow"){
 check("""
 $('next').click();selected===3 && $('detail').innerText.includes('carried')
 """){
 check("""
 $('cases').selectedIndex=1;$('cases').dispatchEvent(new Event('change'));first===1 && checks[3].same && !checks[3].local
 """){
 check("""
 $('cases').selectedIndex=2;$('cases').dispatchEvent(new Event('change'));first===-1
 """){
 check("""
 $('load').click();$('raw').value='{}';$('audit').click();$('modal').open && !!$('error').textContent
 """){
 check("""
 $('raw').value=JSON.stringify({trace:examples[0],firstBadStep:null,checks:[]});$('audit').click();first===2 && !$('modal').open
 """){
 check("""
 window.downloaded=false;HTMLAnchorElement.prototype.click=function(){window.downloaded=this.download==='handoff.json' && this.href.startsWith('blob:')};$('save').click();downloaded
 """){
 web.evaluateJavaScript("replay()"){s,_ in
 try! (s as! String).write(to:root.appendingPathComponent("qa/replay.json"),atomically:true,encoding:.utf8)
 check("""
 $('load').click();$('raw').value=replay();$('audit').click();first===2 && source===3 && !$('modal').open
 """){
 print("PASS desktop, narrow, carried, recovery, clean, invalid, false verdict, export link, replay")
 web.callAsyncJavaScript("""
 const dt=new DataTransfer()
 dt.items.add(new File([JSON.stringify({trace:examples[1]})],"flour.json",{type:"application/json"}))
 $('load').click()
 $('file').files=dt.files
 await $('file').onchange({target:$('file')})
 $('audit').click()
 if(first!==1 || source!==3) return false
 $('load').click()
 $('raw').value=JSON.stringify({trace:[...examples[1],{value:"2",unit:"m"}]})
 $('audit').click()
 return $('modal').open && $('error').innerText.includes("unit")
 """,arguments:[:],in:nil,in:.page){ result in
 guard (try? result.get() as? Bool) == true else {fatalError("File input failed")}
 print("PASS file input and mixed units")
 exit(0)
 }
 }
 }
 }
 }
 }
 }
 }
 }
 }
 }
 }
}}
let runner=Runner()
web.navigationDelegate=runner
web.loadFileURL(root.appendingPathComponent("index.html"),allowingReadAccessTo:root)
DispatchQueue.main.asyncAfter(deadline:.now()+15){exit(2)}
app.run()
