import Foundation
import AVFoundation
import CoreAudio
import Darwin

let args=CommandLine.arguments
guard args.count == 3, ["--capture","--fixture","--fixture-native"].contains(args[1]) else {
    fputs("Usage: HousebotMic --capture|--fixture|--fixture-native SOURCE\n",stderr);exit(2)
}
let source=args[2]
guard source.range(of:"^[a-z][a-z0-9-]{0,63}$",options:.regularExpression) != nil else {exit(2)}
let rate=16000, hop=7680
let epoch=UUID().uuidString
let output=DispatchQueue(label:"housebot.mic.output")
let capacity=DispatchSemaphore(value:2)
var sequence:Int64=0, sampleStart:Int64=0, nativeSequence:Int64=0
var captureDeviceID:UInt32=0
func emit(_ data:Data,_ end:Int64) {
    let seq=sequence, start=sampleStart
    sequence += 1; sampleStart += Int64(hop)
    // Drop rather than back-pressure the real-time audio thread. Lost sequences are explicit.
    guard capacity.wait(timeout:.now()) == .success else {return}
    output.async {
        defer {capacity.signal()}
        let packet:[String:Any] = ["source":source,"epoch":epoch,"sequence":seq,"sampleStart":start,"endUtcNs":end,
                                    "sampleRate":rate,"channels":1,"sampleFormat":"s16le","inputDeviceID":captureDeviceID,"emittedMonotonicNs":DispatchTime.now().uptimeNanoseconds,"pcm":data.base64EncodedString()]
        if let bytes=try? JSONSerialization.data(withJSONObject:packet) {
            FileHandle.standardOutput.write(bytes + Data([10]))
        }
    }
}
func emitNative(_ buffer:AVAudioPCMBuffer,_ when:AVAudioTime,_ start:Int64,_ end:Int64) {
    let seq=nativeSequence;nativeSequence += 1
    let bytesPerSample:Int
    let sampleFormat:String
    switch buffer.format.commonFormat {
    case .pcmFormatFloat32: bytesPerSample=4;sampleFormat="f32le"
    case .pcmFormatFloat64: bytesPerSample=8;sampleFormat="f64le"
    case .pcmFormatInt16: bytesPerSample=2;sampleFormat="s16le"
    case .pcmFormatInt32: bytesPerSample=4;sampleFormat="s32le"
    default: return
    }
    let layout=buffer.format.isInterleaved ? "interleaved":"planar"
    guard capacity.wait(timeout:.now()) == .success else {return}
    var raw=Data()
    let buffers=UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating:buffer.audioBufferList))
    for channelBuffer in buffers {
        let count=Int(buffer.frameLength)*Int(channelBuffer.mNumberChannels)*bytesPerSample
        guard let ptr=channelBuffer.mData,count<=Int(channelBuffer.mDataByteSize) else {capacity.signal();return}
        raw.append(Data(bytes:ptr,count:count))
    }
    guard raw.count==Int(buffer.frameLength)*Int(buffer.format.channelCount)*bytesPerSample else {capacity.signal();return}
    let packet:[String:Any] = ["kind":"native","source":source,"epoch":epoch,"sequence":seq,
        "sampleStart":max(0,when.sampleTime),"sampleTime":when.sampleTime,"hostTime":when.hostTime,
        "hostTimeNs":Int64(AVAudioTime.seconds(forHostTime:when.hostTime)*1e9),"inputDeviceID":captureDeviceID,"emittedMonotonicNs":DispatchTime.now().uptimeNanoseconds,
        "startUtcNs":start,"endUtcNs":end,"sampleRate":buffer.format.sampleRate,
        "channels":buffer.format.channelCount,"sampleCount":buffer.frameLength,"sampleFormat":sampleFormat,
        "layout":layout,"pcm":raw.base64EncodedString()]
    output.async {
        defer {capacity.signal()}
        if let bytes=try? JSONSerialization.data(withJSONObject:packet) {FileHandle.standardOutput.write(bytes + Data([10]))}
    }
}
func nowNs()->Int64 { Int64(Date().timeIntervalSince1970 * 1e9) }
if args[1] == "--fixture" {
    // Deterministic PCM bytes only, no access to any audio device.
    var data=Data();for n in 0..<hop {var v=Int16((n % 251)-125).littleEndian;withUnsafeBytes(of:&v){data.append(contentsOf:$0)}}
    let base=nowNs()
    for i in 0..<4 {emit(data,base+Int64(i)*480_000_000);output.sync {}}
    exit(0)
}
if args[1] == "--fixture-native" {
    for interleaved in [false,true] {
        let format=AVAudioFormat(commonFormat:.pcmFormatFloat32,sampleRate:44100,channels:2,interleaved:interleaved)!
        let buf=AVAudioPCMBuffer(pcmFormat:format,frameCapacity:256)!
        buf.frameLength=256
        let buffers=UnsafeMutableAudioBufferListPointer(buf.mutableAudioBufferList)
        for (j,b) in buffers.enumerated() {
            if let ptr=b.mData?.assumingMemoryBound(to:Float.self) {
                for i in 0..<Int(b.mDataByteSize)/4 {ptr[i]=Float(j+1)+Float(i)/1000}
            }
        }
        let end=nowNs();let start=end-Int64(Double(buf.frameLength)/44100*1e9)
        emitNative(buf,AVAudioTime(hostTime:mach_absolute_time(),sampleTime:0,atRate:44100),start,end)
        output.sync {}
    }
    exit(0)
}
let status=AVCaptureDevice.authorizationStatus(for:.audio)
if status == .notDetermined {
    let done=DispatchSemaphore(value:0);var granted=false
    AVCaptureDevice.requestAccess(for:.audio){ok in granted=ok;done.signal()}
    done.wait();guard granted else {fputs("Microphone permission declined\n",stderr);exit(3)}
} else if status != .authorized {fputs("Microphone permission unavailable\n",stderr);exit(3)}
// The connected device is movable. Never silently relabel an external default
// input as the requested built-in microphone.
func checkedBuiltInInput()->AudioDeviceID? {
    var a=AudioObjectPropertyAddress(mSelector:kAudioHardwarePropertyDefaultInputDevice,
        mScope:kAudioObjectPropertyScopeGlobal,mElement:kAudioObjectPropertyElementMain)
    var id:AudioDeviceID=0,size=UInt32(MemoryLayout<AudioDeviceID>.size)
    guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject),&a,0,nil,&size,&id)==0,id != 0 else{return nil}
    a=AudioObjectPropertyAddress(mSelector:kAudioDevicePropertyTransportType,mScope:kAudioObjectPropertyScopeGlobal,mElement:kAudioObjectPropertyElementMain)
    var transport:UInt32=0;size=UInt32(MemoryLayout<UInt32>.size)
    guard AudioObjectGetPropertyData(id,&a,0,nil,&size,&transport)==0,transport==kAudioDeviceTransportTypeBuiltIn else{return nil}
    return id
}
guard let inputDevice=checkedBuiltInInput() else {
    fputs("Requested built-in microphone is not currently the default; no unrelated input captured.\n",stderr)
    exit(3)
}
captureDeviceID=inputDevice
fputs("Verified built-in CoreAudio input device \(inputDevice), epoch \(epoch)\n",stderr)
let engine=AVAudioEngine()
let input=engine.inputNode
let native=input.outputFormat(forBus:0)
guard native.sampleRate>0,native.channelCount>0,
      let format=AVAudioFormat(commonFormat:.pcmFormatInt16,sampleRate:Double(rate),channels:1,interleaved:true),
      let converter=AVAudioConverter(from:native,to:format) else {exit(4)}
var pending=Data()
let heartbeatLock=NSLock()
var lastCallback=DispatchTime.now().uptimeNanoseconds
// Reinitialize capture with a fresh stream epoch if CoreAudio changes the
// device graph and leaves the existing tap silently stalled. Device output is
// never changed. LaunchAgent supervises this dedicated mic helper only.
func callbackAge()->Double {
    heartbeatLock.lock();let last=lastCallback;heartbeatLock.unlock()
    return Double(DispatchTime.now().uptimeNanoseconds-last)/1e9
}
func restartCapture(_ reason:String) {
    fputs("Microphone capture recovery: \(reason); starting a new stream epoch.\n",stderr)
    exit(6)
}
input.installTap(onBus:0,bufferSize:4096,format:native) {buffer,when in
    guard buffer.frameLength>0,when.isHostTimeValid,when.isSampleTimeValid else{return}
    heartbeatLock.lock();lastCallback=DispatchTime.now().uptimeNanoseconds;heartbeatLock.unlock()
    let elapsed=AVAudioTime.seconds(forHostTime:mach_absolute_time())-AVAudioTime.seconds(forHostTime:when.hostTime)
    let start=nowNs()-Int64(elapsed*1e9)
    let end=start+Int64(Double(buffer.frameLength)/native.sampleRate*1e9)
    emitNative(buffer,when,start,end)
    let frames=AVAudioFrameCount(ceil(Double(buffer.frameLength)*Double(rate)/native.sampleRate)+64)
    guard let converted=AVAudioPCMBuffer(pcmFormat:format,frameCapacity:frames) else {return}
    var consumed=false,error:NSError?
    let conversion=converter.convert(to:converted,error:&error){_,status in
        if consumed {status.pointee = .noDataNow;return nil}
        status.pointee = .haveData;consumed=true;return buffer
    }
    guard error==nil, conversion != .error, converted.frameLength>0,
          let ptr=converted.int16ChannelData?[0] else {return}
    pending.append(Data(bytes:ptr,count:Int(converted.frameLength)*2))
    // Map host monotonic capture time to local UTC at receipt; timestamp remains an estimate.
    while pending.count>=2*hop {
        let remaining=(pending.count/2-hop)
        let packetEnd=end-Int64(remaining)*1_000_000_000/Int64(rate)
        let packet=Data(pending.prefix(2*hop));pending.removeFirst(2*hop);emit(packet,packetEnd)
    }
}
engine.prepare()
do {try engine.start()} catch {fputs("Microphone capture start failed\n",stderr);exit(5)}
let observer=NotificationCenter.default.addObserver(forName:.AVAudioEngineConfigurationChange,object:engine,queue:.main) { _ in
    // Route events can be transient; leave the working engine alone if callbacks recover.
    DispatchQueue.main.asyncAfter(deadline:.now()+2.0) {
        if callbackAge()>1.8 || !engine.isRunning {restartCapture("audio configuration change")}
        if checkedBuiltInInput() != inputDevice {restartCapture("input device changed")}
    }
}
let watchdog=DispatchSource.makeTimerSource(queue:DispatchQueue(label:"housebot.mic.watchdog"))
watchdog.schedule(deadline:.now()+4,repeating:2)
watchdog.setEventHandler {
    if callbackAge()>4 {restartCapture("no valid microphone callbacks")}
}
watchdog.resume()
_ = observer
RunLoop.main.run()
