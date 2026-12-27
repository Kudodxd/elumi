import SwiftUI

/// Kiểu chữ của phụ đề, như bảng Tùy chọn phụ đề của bản Mac. Màu nền thì không đổi được: Elumi dựa vào màu đó để khỏi đọc
/// lại chữ của chính mình.
struct Look: Codable, Equatable {
    static let normal = 34.0  // cỡ chữ mặc định
    var family = ""  // rỗng là phông mặc định của máy
    var size = normal, text = 0xffffff, source = 0xffe08a

    /// Các màu của bản Mac, trừ Lam và Đen vì chìm vào nền.
    static let colours = [(0xffffff, "Trắng"), (0xffff00, "Vàng"), (0xffe08a, "Vàng nhạt"), (0x00ff00, "Lục"), (0x00ffff, "Lục lam"),
                          (0xff00ff, "Hồng tím"), (0xff0000, "Đỏ")]

    /// Các phông trên máy có đủ chữ tiếng Việt.
    static let families = UIFont.familyNames.sorted().filter { name in
        let has = CTFontCopyCharacterSet(Look(family: name).font(12) as CTFont) as NSCharacterSet
        return (has as CharacterSet).isSuperset(of: CharacterSet(charactersIn: "ăâđêôơưĂÂĐÊÔƠƯàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ"))
    }

    func font(_ size: Double) -> UIFont {
        if family.isEmpty { return .systemFont(ofSize: size, weight: .semibold) }
        let bold = [UIFontDescriptor.TraitKey.weight: UIFont.Weight.semibold]
        return UIFont(descriptor: UIFontDescriptor(fontAttributes: [.family: family, .traits: bold]), size: size)
    }

    static func colour(_ rgb: Int) -> UIColor {
        UIColor(red: CGFloat(rgb >> 16) / 255, green: CGFloat(rgb >> 8 & 255) / 255, blue: CGFloat(rgb & 255) / 255, alpha: 1)
    }
}

/// Bảng chọn kiểu chữ. Chọn là đổi ngay, cả trong cửa sổ nổi.
struct LookView: View {
    @Binding var look: Look

    var body: some View {
        NavigationStack {
            Form {
                VStack(spacing: 4) {
                    Text("Lời gốc trong video").font(Font(look.font(look.size * 0.6))).foregroundStyle(Color(Look.colour(look.source)))
                    Text("Bản dịch tiếng Việt").font(Font(look.font(look.size))).foregroundStyle(Color(Look.colour(look.text)))
                }
                .frame(maxWidth: .infinity).listRowBackground(Color(ownColor))
                Picker("Họ phông chữ", selection: $look.family) {
                    Text("Mặc định").tag("")
                    ForEach(Look.families, id: \.self) { Text($0) }
                }
                Slider(value: $look.size, in: 18...72) { Text("Cỡ chữ") }
                colours("Màu phông chữ", $look.text)
                colours("Màu dòng lời gốc", $look.source)
                Button("Đặt lại") { look = Look() }
            }
            .navigationTitle("Kiểu chữ phụ đề")
            .toolbar { CloseButton() }
        }
        .preferredColorScheme(.dark)
    }

    private func colours(_ name: String, _ choice: Binding<Int>) -> some View {
        Picker(name, selection: choice) { ForEach(Look.colours, id: \.0) { Text($0.1).tag($0.0) } }
    }
}
