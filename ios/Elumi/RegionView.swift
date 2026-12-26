import Core
import Engine
import SwiftUI

/// Bản dịch kèm chỗ của nó, tính bằng điểm ảnh của vùng đã chọn.
struct PlacedText {
    let text: String, box: Box, lineHeight: Double
    let background: (blue: Int, green: Int, red: Int)
}

/// Dịch một vùng của màn hình đúng một lần, như truyện tranh hay trò chơi: bản dịch đè lên chỗ chữ gốc.
struct RegionView: View {
    let picture: Bitmap?, model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var area = CGRect.zero
    @State private var chosen: Bitmap?
    @State private var placed: [PlacedText] = []
    @State private var note = "Kéo một khung quanh chỗ cần dịch"

    var body: some View {
        VStack(spacing: 12) {
            Text(note).font(.headline)
            if let chosen, let image = chosen.picture {
                Image(decorative: image, scale: 1).resizable().aspectRatio(contentMode: .fit)
                    .overlay { GeometryReader { place in translations(place.size.width / CGFloat(chosen.width)) } }
            } else if let picture, let image = picture.picture {
                PictureWithBox(image: image, area: $area)
            } else {
                Text("Chưa có ảnh màn hình. Bấm Bắt đầu ở chế độ Đọc phụ đề, mở trang cần dịch vài giây rồi quay lại đây.")
            }
            HStack {
                if chosen == nil {
                    Button("Dịch") { translate() }.disabled(area.isEmpty)
                } else {
                    Button("Chọn vùng khác") { (chosen, placed, note) = (nil, [], "Kéo một khung quanh chỗ cần dịch") }
                }
                Button("Xong") { dismiss() }.fontWeight(.bold)
            }
            .buttonStyle(.bordered)
        }
        .padding()
    }

    private func translations(_ scale: CGFloat) -> some View {
        ForEach(placed.indices, id: \.self) { i in
            let it = placed[i], (b, g, r) = it.background
            Text(it.text).font(.system(size: max(9, it.lineHeight * 0.78 * scale))).minimumScaleFactor(0.4)
                .foregroundStyle(299 * r + 587 * g + 114 * b > 140_000 ? .black : .white)
                .frame(width: (it.box.x1 - it.box.x0) * scale + 6, height: it.box.height * scale + 4, alignment: .leading)
                .background(Color(red: Double(r) / 255, green: Double(g) / 255, blue: Double(b) / 255), in: RoundedRectangle(cornerRadius: 3))
                .offset(x: it.box.x0 * scale - 3, y: it.box.y0 * scale - 2)
        }
    }

    private func translate() {
        guard let part = picture?.crop(area) else { return }
        (chosen, note) = (part, "Đang dịch…")
        Task {
            do {
                placed = try await model.translateAll(part)
                note = placed.isEmpty ? "Không thấy chữ nào trong vùng này." : "Bản dịch"
            } catch { note = error.localizedDescription }
        }
    }
}

/// Ảnh màn hình với một khung vàng kéo được.
struct PictureWithBox: View {
    let image: CGImage
    @Binding var area: CGRect  // tỉ lệ 0…1 của ảnh

    var body: some View {
        Image(decorative: image, scale: 1).resizable().aspectRatio(contentMode: .fit)
            .overlay {
                GeometryReader { place in
                    let size = place.size
                    Rectangle().stroke(.yellow, lineWidth: 3)
                        .frame(width: area.width * size.width, height: area.height * size.height)
                        .offset(x: area.minX * size.width, y: area.minY * size.height)
                    Color.clear.contentShape(Rectangle()).gesture(DragGesture(minimumDistance: 10).onChanged { drag in
                        let (a, b) = (drag.startLocation, drag.location)
                        let new = CGRect(x: min(a.x, b.x) / size.width, y: min(a.y, b.y) / size.height,
                                         width: abs(a.x - b.x) / size.width, height: abs(a.y - b.y) / size.height)
                            .intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
                        if new.width > 0.05 && new.height > 0.03 { area = new }
                    })
                }
            }
    }
}
