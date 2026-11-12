import SwiftUI

/// Lighting overlays follow the traces in the original 320 × 320 artwork.
struct AnimatedBordercoreLogo: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var appearedAt = Date()

    var body: some View {
        Group {
            if reduceMotion || scenePhase != .active {
                logo
            } else {
                TimelineView(.animation(minimumInterval: 1.0 / 30)) { timeline in
                    let elapsed = max(0, timeline.date.timeIntervalSince(appearedAt))
                    // Circuitry starts first; the original lettering reaches full brightness next.
                    let power = min(max((elapsed - 0.25) / 0.65, 0), 1)
                    let breathingTime = max(0, elapsed - 0.9)
                    let breath = (1 - cos(breathingTime * 2 * .pi / 4.8)) / 2
                    logo
                        .brightness(-0.55 * (1 - power))
                        // Let the neon dim between breaths so the bloom has a visible contrast.
                        .colorMultiply(Color(white: 1 - power * 0.18 * (1 - breath)))
                        .overlay {
                            // Bloom the artwork's own neon colors without moving the lettering.
                            // Contrast suppresses the JPEG's dark background before screen blending.
                            GeometryReader { geometry in
                                logo
                                    .contrast(1.5)
                                    .blur(radius: geometry.size.width * (0.012 + 0.012 * breath))
                                    .opacity(power * (0.05 + 0.75 * breath))
                            }
                            .clipped()
                            .blendMode(.screen)
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                        }
                        .overlay {
                            Canvas { context, size in
                                drawPulses(context: context, size: size, elapsed: elapsed)
                            }
                            .blendMode(.screen)
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                        }
                        .compositingGroup()
                }
            }
        }
        .aspectRatio(1, contentMode: .fit)
        .accessibilityLabel("Bordercore logo")
        .onAppear { appearedAt = Date() }
    }

    private var logo: some View {
        Image("BordercoreLogo")
            .resizable()
            .scaledToFit()
    }

    private func drawPulses(context: GraphicsContext, size: CGSize, elapsed: Double) {
        // Coordinates intentionally track the asset, rather than a generic border.
        let traces: [(points: [CGPoint], color: Color, delay: Double)] = [
            ([CGPoint(x: 74, y: 194), CGPoint(x: 74, y: 77),
              CGPoint(x: 103, y: 49), CGPoint(x: 190, y: 49)], .cyan, 0),
            ([CGPoint(x: 62, y: 271), CGPoint(x: 86, y: 271),
              CGPoint(x: 103, y: 256), CGPoint(x: 227, y: 256),
              CGPoint(x: 275, y: 208), CGPoint(x: 275, y: 130),
              CGPoint(x: 289, y: 116), CGPoint(x: 289, y: 99)], .pink, 0.45),
            ([CGPoint(x: 66, y: 280), CGPoint(x: 93, y: 280),
              CGPoint(x: 108, y: 266), CGPoint(x: 145, y: 266),
              CGPoint(x: 153, y: 274), CGPoint(x: 208, y: 274)], .cyan, 0.9)
        ]

        let scale = min(size.width, size.height) / 320
        for trace in traces {
            let time = elapsed - trace.delay
            guard time >= 0 else { continue }
            // A short startup pass, then a quiet interval between subsequent passes.
            let phase = time.truncatingRemainder(dividingBy: 6)
            let duration = 1.8
            guard phase < duration else { continue }
            let progress = phase / duration
            let head = progress * 1.16
            let tail = max(0, head - 0.16)
            var path = Path()
            for (index, point) in trace.points.enumerated() {
                let scaled = CGPoint(x: point.x * scale, y: point.y * scale)
                if index == 0 { path.move(to: scaled) } else { path.addLine(to: scaled) }
            }
            let pulse = path.trimmedPath(from: min(tail, 1), to: min(head, 1))
            let opacity = min(1, min(progress / 0.12, (1 - progress) / 0.18))
            var glow = context
            glow.opacity = opacity * 0.8
            glow.addFilter(.blur(radius: 4 * scale))
            glow.stroke(pulse, with: .color(trace.color), style: StrokeStyle(lineWidth: 5 * scale, lineCap: .round))
            var core = context
            core.opacity = opacity * 0.9
            core.stroke(pulse, with: .color(trace.color), style: StrokeStyle(lineWidth: 1.6 * scale, lineCap: .round))
            core.stroke(pulse, with: .color(.white.opacity(0.8)), style: StrokeStyle(lineWidth: 0.6 * scale, lineCap: .round))
        }
    }
}

#Preview {
    AnimatedBordercoreLogo()
        .frame(width: 280)
        .padding()
}
