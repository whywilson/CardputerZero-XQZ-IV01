// Generated-preview harness: renders the actual shared UI without a device.
#include "../main/ui.hpp"
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <vector>

static constexpr int width = 320, height = 170;
static std::vector<uint8_t> frame(width * height * 2);
static void flush(lv_display_t* display, const lv_area_t* area, uint8_t* pixels) {
    const int row_bytes = (area->x2 - area->x1 + 1) * 2;
    for (int y = area->y1; y <= area->y2; ++y)
        std::memcpy(frame.data() + (y * width + area->x1) * 2,
                    pixels + (y - area->y1) * row_bytes, row_bytes);
    lv_display_flush_ready(display);
}

int main(int argc, char** argv) {
    if (argc != 2) { std::fprintf(stderr, "Usage: preview OUTPUT_DIRECTORY\n"); return 2; }
    lv_init();
    auto* display = lv_display_create(width, height);
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    std::vector<uint8_t> buffer(width * height * 2);
    lv_display_set_buffers(display, buffer.data(), nullptr, buffer.size(), LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(display, flush);
    UI ui;
    ui.init();
    ui.valid = true;
    ui.state = {{"usb", "1"}, {"enabled", "1"}, {"mode", "1280x720@60"},
                {"scale", "1.25"}, {"transform", "normal"}, {"autostart", "1"}};
    ui.message = "Ready to configure your display";
    const char* names[] = {"control-panel", "desktop-controls"};
    const int selections[] = {2, 5};
    for (int i = 0; i < 2; ++i) {
        ui.selected = selections[i];
        ui.render(false);
        lv_obj_update_layout(lv_screen_active());
        lv_refr_now(display);
        std::string path = std::string(argv[1]) + "/" + names[i] + ".rgb565";
        FILE* output = std::fopen(path.c_str(), "wb");
        if (!output) { std::perror(path.c_str()); return 1; }
        bool ok = std::fwrite(frame.data(), 1, frame.size(), output) == frame.size();
        if (std::fclose(output) || !ok) return 1;
    }
    lv_deinit();
    return 0;
}
