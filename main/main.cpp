#include "lvgl/lvgl.h"
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <sys/prctl.h>
#include <fcntl.h>
#include <signal.h>
#include <unistd.h>
#include <dirent.h>
#include <algorithm>
#include <chrono>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <sstream>
#include <string>

// All input, child I/O and LVGL calls run on the main thread.
static volatile sig_atomic_t running = 1;
static void stop(int) { running = 0; }
static uint64_t ms() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
// Match the Debian sysroot used by the sibling application.
extern "C" { void __libc_csu_init() {} void __libc_csu_fini() {} }

static std::string clean(const std::string& text, size_t limit = 160) {
    std::string out;
    for (unsigned char c : text) {
        if (out.size() >= limit) break;
        if (c >= 32 && c < 127) out += static_cast<char>(c);
        else if (c == '\n' || c == '\r' || c == '\t') out += ' ';
    }
    while (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

static std::string framebuffer() {
    const char* env = getenv("LV_LINUX_FBDEV_DEVICE");
    if (!env || !*env) env = getenv("APPLAUNCH_LINUX_FBDEV_DEVICE");
    if (env && *env) return env;
    FILE* f = fopen("/proc/fb", "r");
    char line[256];
    int number;
    std::string path;
    while (f && fgets(line, sizeof(line), f)) {
        if ((strstr(line, "fb_st7789v") || strstr(line, "panel-mipi-dbid") ||
             strstr(line, "st7789")) && sscanf(line, "%d", &number) == 1) {
            path = "/dev/fb" + std::to_string(number);
            break;
        }
    }
    if (f) fclose(f);
    return path;
}

static int keyboard() {
    const char* env = getenv("LV_LINUX_KEYBOARD_DEVICE");
    if (!env || !*env) env = getenv("APPLAUNCH_LINUX_KEYBOARD_DEVICE");
    if (env && *env) return open(env, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    DIR* dir = opendir("/dev/input");
    if (!dir) return -1;
    int result = -1;
    while (auto* entry = readdir(dir)) {
        if (strncmp(entry->d_name, "event", 5)) continue;
        std::string path = std::string("/dev/input/") + entry->d_name;
        int fd = open(path.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) continue;
        char name[256]{};
        ioctl(fd, EVIOCGNAME(sizeof(name)), name);
        std::string lower(name);
        std::transform(lower.begin(), lower.end(), lower.begin(),
                       [](unsigned char c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; });
        if (lower.find("tca8418") != std::string::npos) { result = fd; break; }
        close(fd);
    }
    closedir(dir);
    return result;
}

struct Backend {
    pid_t pid = -1;
    int fd = -1, result = 0;
    bool exited = false, eof = false, timed_out = false;
    uint64_t started = 0;
    std::string command, output;
    bool busy() const { return pid > 0; }
    bool start(const std::string& controller, const std::string& action) {
        int pipefd[2];
        if (pipe2(pipefd, O_CLOEXEC) < 0) return false;
        pid = fork();
        if (pid < 0) { close(pipefd[0]); close(pipefd[1]); return false; }
        if (!pid) {
            setsid();
            prctl(PR_SET_PDEATHSIG, SIGTERM);
            if (getppid() == 1) _exit(1);
            close(pipefd[0]);
            dup2(pipefd[1], STDOUT_FILENO);
            dup2(pipefd[1], STDERR_FILENO);
            close(pipefd[1]);
            int nullfd = open("/dev/null", O_RDONLY);
            if (nullfd >= 0) { dup2(nullfd, STDIN_FILENO); close(nullfd); }
            // Fixed argument vector: backend output never becomes shell code.
            if (action == "status")
                execlp("python3", "python3", controller.c_str(), "status", "--ui", nullptr);
            else execlp("python3", "python3", controller.c_str(), action.c_str(), nullptr);
            dprintf(STDERR_FILENO, "Cannot launch controller: %s", strerror(errno));
            _exit(127);
        }
        close(pipefd[1]);
        fd = pipefd[0];
        fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
        command = action; output.clear(); started = ms();
        exited = eof = timed_out = false; result = 0;
        return true;
    }
    bool poll() {
        if (!busy()) return false;
        char buffer[1024];
        // Bound work per frame even if a faulty backend continuously writes.
        for (int i = 0; i < 32 && !eof; ++i) {
            ssize_t n = read(fd, buffer, sizeof(buffer));
            if (n > 0) {
                if (output.size() < 16384)
                    output.append(buffer, std::min<size_t>(n, 16384 - output.size()));
            } else if (n == 0) eof = true;
            else if (errno != EINTR) { if (errno != EAGAIN && errno != EWOULDBLOCK) eof = true; break; }
        }
        if (!exited) {
            pid_t reaped = waitpid(pid, &result, WNOHANG);
            if (reaped == pid || (reaped < 0 && errno == ECHILD)) exited = true;
        }
        if (ms() - started > (command == "status" ? 15000u : 45000u)) {
            kill(-pid, SIGKILL); kill(pid, SIGKILL);
            timed_out = true;
            // A descendant may retain the pipe; timeout must still finish.
            eof = true;
        }
        if (!exited || !eof) return false;
        close(fd); fd = -1; pid = -1;
        return true;
    }
    bool success() const { return !timed_out && WIFEXITED(result) && WEXITSTATUS(result) == 0; }
    void cancel() {
        if (busy()) {
            kill(-pid, SIGKILL); kill(pid, SIGKILL);
            while (waitpid(pid, nullptr, 0) < 0 && errno == EINTR) {}
        }
        if (fd >= 0) close(fd);
        fd = -1; pid = -1;
    }
};

#include "ui.hpp"

int main(int argc, char** argv) {
    signal(SIGINT, stop); signal(SIGTERM, stop);
    int lock = open("/tmp/M5CardputerZero-APPLaunch_fcntl.lock", O_CREAT | O_RDWR | O_CLOEXEC, 0666);
    struct flock fl{}; fl.l_type = F_WRLCK; fl.l_whence = SEEK_SET;
    if (lock < 0 || fcntl(lock, F_SETLK, &fl) < 0) {
        fprintf(stderr, "APPLaunch lock unavailable\n"); if (lock >= 0) close(lock); return 1;
    }
    ftruncate(lock, 0); dprintf(lock, "%d\n", getpid());
    std::string fb = framebuffer();
    if (fb.empty()) { fprintf(stderr, "SPI framebuffer not found\n"); close(lock); return 2; }
    int probe = open(fb.c_str(), O_RDWR | O_CLOEXEC);
    if (probe < 0) { perror(fb.c_str()); close(lock); return 2; }
    close(probe);
    lv_init();
    auto* display = lv_linux_fbdev_create();
    lv_linux_fbdev_set_file(display, fb.c_str());
    if (lv_display_get_horizontal_resolution(display) != 320 || lv_display_get_vertical_resolution(display) != 170) {
        fprintf(stderr, "Expected 320x170 SPI framebuffer\n"); lv_deinit(); close(lock); return 2;
    }
    UI ui; ui.init();
    Backend backend;
    const std::string controller = argc > 1 ? argv[1] : "/usr/share/APPLaunch/apps/xqz-display/controller.py";
    static const char* actions[] = {"toggle", "mode-next", "scale-next", "transform-next", "autostart-toggle", "desktop"};
    int keys = keyboard();
    bool dropped = false;
    uint64_t last = ms(), next_status = 0, next_keyboard = last + 2000, message_until = 0;
    std::string pending;
    while (running) {
        uint64_t now = ms();
        if (keys < 0 && now >= next_keyboard) { keys = keyboard(); next_keyboard = now + 2000; }
        input_event e{};
        for (int count = 0; keys >= 0 && count < 64; ++count) {
            ssize_t n = read(keys, &e, sizeof(e));
            if (n != sizeof(e)) {
                if (n == 0 || (n < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) { close(keys); keys = -1; }
                break;
            }
            if (e.type == EV_SYN && e.code == SYN_DROPPED) { dropped = true; continue; }
            if (dropped) { if (e.type == EV_SYN && e.code == SYN_REPORT) dropped = false; continue; }
            if (e.type != EV_KEY || !e.value) continue;
            if (e.code == KEY_ESC) { running = 0; break; }
            // TCA8418 M5Stack keymap uses physical punctuation scan codes:
            // semicolon=79 (up), comma=90 (left), period=91 (down), slash=92 (right).
            // Retain standard Linux punctuation codes for mediated keyboards.
            if (e.code == KEY_UP || e.code == KEY_SEMICOLON || e.code == 79) ui.selected = (ui.selected + 5) % 6;
            else if (e.code == KEY_DOWN || e.code == KEY_DOT || e.code == KEY_HIRAGANA || e.code == KEY_KPDOT) ui.selected = (ui.selected + 1) % 6;
            else if (e.value == 1 && (e.code == KEY_LEFT || e.code == KEY_RIGHT || e.code == KEY_COMMA ||
                     e.code == KEY_SLASH || e.code == 90 || e.code == 92 || e.code == KEY_ENTER || e.code == KEY_KPENTER)) {
                if ((!backend.busy() || backend.command == "status") && pending.empty()) pending = actions[ui.selected];
            }
        }
        if (!running) break;
        if (backend.poll()) {
            if (!backend.success()) {
                ui.error = true;
                ui.message = backend.timed_out ? "Controller timed out" : "Error: " + clean(backend.output);
                if (ui.message == "Error: ") ui.message += "controller exited unsuccessfully";
                message_until = now + 8000;
            } else if (backend.command == "status") {
                std::map<std::string, std::string> fresh;
                std::istringstream lines(backend.output); std::string line;
                while (std::getline(lines, line)) {
                    auto eq = line.find('=');
                    if (eq != std::string::npos) fresh[line.substr(0, eq)] = clean(line.substr(eq + 1));
                }
                bool complete = true;
                for (auto key : {"enabled", "usb", "mode", "scale", "transform", "autostart"})
                    if (!fresh.count(key)) complete = false;
                if (complete) {
                    ui.state = std::move(fresh); ui.valid = true;
                    if (now >= message_until) { ui.error = false; ui.message = ui.get("message"); if (ui.message == "--" || ui.message.empty()) ui.message = "Ready to configure your display"; }
                } else if (now >= message_until) { ui.error = true; ui.message = "Controller returned incomplete status"; }
            } else {
                ui.error = false;
                ui.message = clean(backend.output);
                if (ui.message.empty()) ui.message = "Display settings updated";
                message_until = now + 6000;
                next_status = 0;
            }
        }
        if (!backend.busy()) {
            std::string action;
            if (!pending.empty()) { action = pending; pending.clear(); }
            else if (now >= next_status) { action = "status"; next_status = now + 2000; }
            if (!action.empty() && !backend.start(controller, action)) {
                ui.error = true; ui.message = "Cannot start controller: " + std::string(strerror(errno));
                message_until = now + 8000;
            }
        }
        ui.render(backend.busy() && backend.command != "status");
        lv_tick_inc(static_cast<uint32_t>(now - last)); last = now;
        lv_timer_handler(); usleep(10000);
    }
    backend.cancel();
    if (keys >= 0) close(keys);
    lv_deinit(); close(lock);
    return 0;
}
