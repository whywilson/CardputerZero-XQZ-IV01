#pragma once

#include "lvgl/lvgl.h"
#include <algorithm>
#include <map>
#include <string>
#include <utility>

// Shared device UI; host previews instantiate this same implementation.
struct UI {
    static std::string clean_value(const std::string& text, size_t limit = 160) {
        std::string out;
        for (unsigned char c : text) {
            if (out.size() >= limit) break;
            if (c >= 32 && c < 127) out += static_cast<char>(c);
            else if (c == '\n' || c == '\r' || c == '\t') out += ' ';
        }
        while (!out.empty() && out.back() == ' ') out.pop_back();
        return out;
    }
    lv_obj_t *status, *notice, *position, *cards[5], *names[5], *values[5];
    int selected = 0;
    std::map<std::string, std::string> state;
    bool valid = false, error = false;
    std::string message = "Reading display status...";
    std::string rendered;
    static lv_obj_t* label(lv_obj_t* parent, int x, int y, int width,
                           const lv_font_t* font, unsigned color) {
        auto* l = lv_label_create(parent);
        lv_obj_set_pos(l, x, y); lv_obj_set_width(l, width);
        lv_obj_set_style_text_font(l, font, 0);
        lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
        lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
        return l;
    }
    void init() {
        auto* root = lv_screen_active();
        lv_obj_set_style_bg_color(root, lv_color_hex(0x08191e), 0);
        lv_obj_set_style_bg_opa(root, LV_OPA_COVER, 0);
        lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
        auto* title = label(root, 10, 5, 230, &lv_font_montserrat_18, 0xe5faf5);
        lv_label_set_text(title, "XQZ-IV01");
        position = label(root, 266, 10, 44, &lv_font_montserrat_10, 0x6f9e9f);
        lv_obj_set_style_text_align(position, LV_TEXT_ALIGN_RIGHT, 0);
        status = label(root, 11, 28, 300, &lv_font_montserrat_10, 0x74d9c1);
        for (int i = 0; i < 5; ++i) {
            cards[i] = lv_obj_create(root);
            lv_obj_set_pos(cards[i], 8, 43 + 20 * i); lv_obj_set_size(cards[i], 304, 19);
            lv_obj_remove_flag(cards[i], LV_OBJ_FLAG_SCROLLABLE);
            lv_obj_set_style_pad_all(cards[i], 0, 0);
            lv_obj_set_style_radius(cards[i], 4, 0);
            lv_obj_set_style_border_width(cards[i], 0, 0);
            lv_obj_set_style_shadow_width(cards[i], 0, 0);
            names[i] = label(cards[i], 8, 2, 185, &lv_font_montserrat_12, 0xc4dddc);
            values[i] = label(cards[i], 193, 3, 101, &lv_font_montserrat_10, 0x83b5af);
            lv_obj_set_style_text_align(values[i], LV_TEXT_ALIGN_RIGHT, 0);
        }
        notice = label(root, 10, 146, 300, &lv_font_montserrat_10, 0x8fb6b4);
        lv_label_set_long_mode(notice, LV_LABEL_LONG_SCROLL_CIRCULAR);
        auto* hint = label(root, 10, 159, 300, &lv_font_montserrat_10, 0x537c80);
        lv_label_set_text(hint, "UP/DOWN select   LEFT/RIGHT/ENTER apply   ESC exit");
    }
    std::string get(const char* key) const {
        auto it = state.find(key); return it == state.end() ? "--" : clean_value(it->second, 40);
    }
    void render(bool busy) {
        // Avoid restarting the message marquee or redrawing SPI on idle ticks.
        std::string signature = std::to_string(selected) + (busy ? "b" : "i") +
            (valid ? "v" : "u") + (error ? "e" : "o") + message;
        for (const auto& entry : state) signature += '\n' + entry.first + '=' + entry.second;
        if (signature == rendered) return;
        rendered = std::move(signature);
        std::string live = valid ? std::string(get("usb") == "1" ? "USB CONNECTED" : "USB OFFLINE") +
            "  /  " + (get("enabled") == "1" ? "DISPLAY ON" : "DISPLAY OFF") + "  /  " + get("mode") : "WAITING FOR CONTROLLER";
        lv_label_set_text(status, live.c_str());
        lv_obj_set_style_text_color(status, lv_color_hex(valid && get("usb") == "1" ? 0x74d9c1 : 0xd8ac6c), 0);
        static const char* titles[] = {"External display", "Resolution", "UI scale", "Orientation", "Start at boot", "Open desktop"};
        std::string data[] = {valid ? (get("enabled") == "1" ? "ON" : "OFF") : "--", get("mode"),
            valid ? get("scale") + "x" : "--", get("transform"),
            valid ? (get("autostart") == "1" ? "ON" : "OFF") : "--", "OPEN >"};
        int top = std::max(0, selected - 4);
        for (int i = 0; i < 5; ++i) {
            int index = top + i;
            bool focused = index == selected;
            lv_obj_set_style_bg_color(cards[i], lv_color_hex(focused ? 0x17534f : 0x0d252b), 0);
            lv_obj_set_style_bg_opa(cards[i], LV_OPA_COVER, 0);
            lv_obj_set_style_text_color(names[i], lv_color_hex(focused ? 0xeefffa : 0xb8d1d1), 0);
            lv_obj_set_style_text_color(values[i], lv_color_hex(focused ? 0x78f1cd : 0x79aaa6), 0);
            lv_label_set_text(names[i], titles[index]); lv_label_set_text(values[i], data[index].c_str());
        }
        std::string counter = std::to_string(selected + 1) + " / 6";
        lv_label_set_text(position, counter.c_str());
        lv_label_set_text(notice, (busy ? ("Working... " + message) : message).c_str());
        lv_obj_set_style_text_color(notice, lv_color_hex(error ? 0xffad87 : 0x8fb6b4), 0);
    }
};
