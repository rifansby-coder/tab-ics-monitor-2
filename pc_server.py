import socket
import struct
import threading
import time
import io
import tkinter as tk
from tkinter import ttk, messagebox
import subprocess
import mss
from PIL import Image
import pyautogui

# Matikan failsafe pojok layar agar kursor dari tablet tidak memicu error saat menyentuh sudut
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

VIDEO_PORT = 5005
TOUCH_PORT = 5006


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class TabMonitorServer:
    def __init__(self, root):
        self.root = root
        self.root.title("Tab A6 Monitor Server (Windows)")
        self.root.geometry("420x360")
        self.root.resizable(False, False)

        self.running = False
        self.client_conn = None
        self.screen_w, self.screen_h = pyautogui.size()

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 12, "pady": 6}

        info_frame = ttk.LabelFrame(self.root, text="Info Koneksi")
        info_frame.pack(fill="x", **pad)

        ip_addr = get_local_ip()
        ttk.Label(
            info_frame,
            text=f"IP Wi-Fi PC : {ip_addr}  (Port Video: {VIDEO_PORT} | Touch: {TOUCH_PORT})",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", padx=8, pady=4)

        ttk.Label(
            info_frame,
            text="Mode Kabel USB: Gunakan IP 127.0.0.1 di Tab setelah klik 'Aktifkan USB ADB'",
            font=("Segoe UI", 8),
        ).pack(anchor="w", padx=8, pady=(0, 6))

        cfg_frame = ttk.LabelFrame(self.root, text="Pengaturan Performa (PC Spek Rendah)")
        cfg_frame.pack(fill="x", **pad)

        # Resolusi
        row1 = ttk.Frame(cfg_frame)
        row1.pack(fill="x", padx=8, pady=4)
        ttk.Label(row1, text="Resolusi Kirim (16:10):").pack(side="left")
        self.res_var = tk.StringVar(value="1280x800")
        res_combo = ttk.Combobox(
            row1,
            textvariable=self.res_var,
            values=["1280x800", "1024x640", "800x500"],
            state="readonly",
            width=14,
        )
        res_combo.pack(side="right")

        # Kualitas JPEG
        row2 = ttk.Frame(cfg_frame)
        row2.pack(fill="x", padx=8, pady=4)
        ttk.Label(row2, text="Kualitas Gambar (30-90):").pack(side="left")
        self.qual_var = tk.IntVar(value=65)
        ttk.Spinbox(row2, from_=30, to=90, increment=5, textvariable=self.qual_var, width=12).pack(side="right")

        # Target FPS
        row3 = ttk.Frame(cfg_frame)
        row3.pack(fill="x", padx=8, pady=4)
        ttk.Label(row3, text="Target FPS (10-30):").pack(side="left")
        self.fps_var = tk.IntVar(value=20)
        ttk.Spinbox(row3, from_=10, to=30, increment=2, textvariable=self.fps_var, width=12).pack(side="right")

        # Tombol Aksi
        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill="x", **pad)

        self.start_btn = ttk.Button(btn_frame, text="Mulai Server", command=self.toggle_server)
        self.start_btn.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.usb_btn = ttk.Button(btn_frame, text="Aktifkan USB ADB", command=self.setup_adb_reverse)
        self.usb_btn.pack(side="right", expand=True, fill="x", padx=(4, 0))

        self.status_var = tk.StringVar(value="Status: Siap. Klik 'Mulai Server'.")
        ttk.Label(self.root, textvariable=self.status_var, foreground="#1a5fb4", font=("Segoe UI", 9)).pack(
            anchor="w", padx=14, pady=6
        )

    def setup_adb_reverse(self):
        try:
            r1 = subprocess.run(
                ["adb", "reverse", f"tcp:{VIDEO_PORT}", f"tcp:{VIDEO_PORT}"],
                capture_output=True,
                text=True,
            )
            r2 = subprocess.run(
                ["adb", "reverse", f"tcp:{TOUCH_PORT}", f"tcp:{TOUCH_PORT}"],
                capture_output=True,
                text=True,
            )
            if r1.returncode == 0 and r2.returncode == 0:
                messagebox.showinfo(
                    "USB ADB Siap",
                    "Port forwarding USB berhasil!\nDi aplikasi Tab A6, masukkan IP: 127.0.0.1 lalu tekan Hubungkan.",
                )
            else:
                err = r1.stderr or r2.stderr or "Pastikan USB Debugging aktif & adb.exe tersedia."
                messagebox.showerror("Gagal ADB", f"ADB gagal dijalankan:\n{err}")
        except FileNotFoundError:
            messagebox.showerror(
                "ADB Tidak Ditemukan",
                "File adb.exe belum ada di PATH Windows.\nUntuk sementara gunakan koneksi Wi-Fi dengan IP di atas.",
            )

    def toggle_server(self):
        if not self.running:
            self.running = True
            self.start_btn.config(text="Hentikan Server")
            self.status_var.set("Status: Menunggu koneksi dari Tab A6...")
            threading.Thread(target=self._video_server_loop, daemon=True).start()
            threading.Thread(target=self._touch_server_loop, daemon=True).start()
        else:
            self.running = False
            self.start_btn.config(text="Mulai Server")
            self.status_var.set("Status: Server dihentikan.")

    def _video_server_loop(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", VIDEO_PORT))
        srv.listen(1)
        srv.settimeout(1.0)

        while self.running:
            try:
                conn, addr = srv.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.status_var.set(f"Status: Terhubung dengan Tab ({addr[0]})")
                self._stream_frames(conn)
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    self.status_var.set(f"Status: Koneksi terputus ({e})")

        srv.close()

    def _stream_frames(self, conn):
        with mss.mss() as sct:
            monitor = sct.monitors[1]  # Monitor utama
            while self.running:
                t0 = time.time()
                try:
                    w_str, h_str = self.res_var.get().split("x")
                    target_w, target_h = int(w_str), int(h_str)
                    quality = max(30, min(90, int(self.qual_var.get())))
                    fps = max(5, min(30, int(self.fps_var.get())))

                    raw = sct.grab(monitor)
                    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                    img = img.resize((target_w, target_h), Image.BILINEAR)

                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=quality, optimize=False)
                    data = buf.getvalue()

                    # Kirim panjang byte (4 byte big-endian) + payload JPEG
                    conn.sendall(struct.pack(">I", len(data)) + data)

                    elapsed = time.time() - t0
                    delay = max(0.0, (1.0 / fps) - elapsed)
                    if delay > 0:
                        time.sleep(delay)
                except Exception:
                    break
        try:
            conn.close()
        except Exception:
            pass
        if self.running:
            self.status_var.set("Status: Tab terputus. Menunggu koneksi ulang...")

    def _touch_server_loop(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", TOUCH_PORT))
        srv.listen(1)
        srv.settimeout(1.0)

        while self.running:
            try:
                conn, _ = srv.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self._handle_touch_events(conn)
            except socket.timeout:
                continue
            except Exception:
                pass

        srv.close()

    def _handle_touch_events(self, conn):
        buf = ""
        while self.running:
            try:
                chunk = conn.recv(1024).decode("utf-8", errors="ignore")
                if not chunk:
                    break
                buf += chunk
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    self._process_command(line.strip())
            except Exception:
                break
        try:
            conn.close()
        except Exception:
            pass

    def _process_command(self, cmd):
        # Format perintah dari Android:
        # DOWN:nx:ny | MOVE:nx:ny | UP:nx:ny | RCLICK:nx:ny | SCROLL:dy
        parts = cmd.split(":")
        if not parts:
            return
        action = parts[0]
        try:
            if action in ("DOWN", "MOVE", "UP", "RCLICK") and len(parts) == 3:
                nx = max(0.0, min(1.0, float(parts[1])))
                ny = max(0.0, min(1.0, float(parts[2])))
                px = int(nx * self.screen_w)
                py = int(ny * self.screen_h)

                if action == "DOWN":
                    pyautogui.moveTo(px, py)
                    pyautogui.mouseDown(button="left")
                elif action == "MOVE":
                    pyautogui.moveTo(px, py)
                elif action == "UP":
                    pyautogui.moveTo(px, py)
                    pyautogui.mouseUp(button="left")
                elif action == "RCLICK":
                    pyautogui.moveTo(px, py)
                    pyautogui.rightClick()
            elif action == "SCROLL" and len(parts) == 2:
                dy = int(float(parts[1]))
                pyautogui.scroll(dy)
        except Exception:
            pass


if __name__ == "__main__":
    root = tk.Tk()
    app = TabMonitorServer(root)
    root.mainloop()
