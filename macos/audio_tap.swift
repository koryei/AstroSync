// Optional macOS system-audio tap helper for AirPods / speakers (no BlackHole needed).
// Requires macOS 13+ and Screen Recording permission on your terminal app.
//
// Compile on your Mac:
//   swiftc -O macos/audio_tap.swift -o macos/audio_tap \
//     -framework ScreenCaptureKit -framework CoreMedia -framework AVFoundation
//
// Run with AstroSync:
//   python3 -m astrosync run --audio tap --tap-cmd "./macos/audio_tap" \
//     --transport serial --serial-port /dev/cu.usbmodemXXXX
//
// Outputs raw little-endian mono float32 PCM samples at 44100 Hz to stdout.
// Note: This file was authored on Linux and must be compiled/verified on macOS.

import AVFoundation
import CoreMedia
import Foundation
import ScreenCaptureKit

final class AudioStreamOutput: NSObject, SCStreamOutput {
    private let targetHandle = FileHandle.standardOutput

    func stream(
        _ stream: SCStream,
        didOutputSampleBuffer sampleBuffer: CMSampleBuffer,
        of outputType: SCStreamOutputType
    ) {
        guard outputType == .audio, sampleBuffer.isValid else { return }
        guard let blockBuffer = CMSampleBufferGetDataBuffer(sampleBuffer) else { return }

        var totalLength = 0
        var pointer: UnsafeMutablePointer<Int8>?
        let status = CMBlockBufferGetDataPointer(
            blockBuffer,
            atOffset: 0,
            lengthAtOffsetOut: nil,
            totalLengthOut: &totalLength,
            dataPointerOut: &pointer
        )
        guard status == kCMBlockBufferNoErr, let rawPtr = pointer, totalLength >= 4 else { return }

        let floatCount = totalLength / MemoryLayout<Float>.size
        let floats = rawPtr.withMemoryRebound(to: Float.self, capacity: floatCount) { buf in
            Array(UnsafeBufferPointer(start: buf, count: floatCount))
        }
        floats.withUnsafeBufferPointer { buf in
            let data = Data(buffer: buf)
            targetHandle.write(data)
        }
    }
}

@main
struct AstroSyncAudioTap {
    static func main() async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        guard let display = content.displays.first else {
            fputs("No display found for ScreenCaptureKit audio capture.\n", stderr)
            exit(1)
        }

        let filter = SCContentFilter(display: display, excludingWindows: [])
        let config = SCStreamConfiguration()
        config.capturesAudio = true
        config.excludesCurrentProcessAudio = true
        config.sampleRate = 44100
        config.channelCount = 1
        // Minimize unused video overhead while capturing system audio only.
        config.width = 2
        config.height = 2
        config.minimumFrameInterval = CMTime(value: 1, timescale: 1)

        let output = AudioStreamOutput()
        let stream = SCStream(filter: filter, configuration: config, delegate: nil)
        try stream.addStreamOutput(output, type: .audio, sampleHandlerQueue: .global(qos: .userInteractive))
        try await stream.startCapture()

        fputs("AstroSync audio tap active (AirPods / speakers -> stdout PCM).\n", stderr)
        dispatchMain()
    }
}
