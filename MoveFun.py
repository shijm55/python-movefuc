import tkinter as tk
from tkinter import messagebox
import pyautogui
import threading
import time
import random

class MouseMoverApp:
    def __init__(self, root):
        self.root = root
        self.root.title("For my honey!")
        self.root.geometry("300x320")
        self.root.attributes("-topmost", True)

        self.is_running = False
        self.thread = None

        self.canvas = tk.Canvas(root, width=300, height=150, bg="black")
        self.canvas.pack(pady=10)

        # 説明ラベル
        self.label = tk.Label(root, text="停止中", fg="red", font=("MS Gothic", 12, "bold"))
        self.label.pack(pady=10)

        # スタートボタン
        self.start_button = tk.Button(root, text="スタート", command=self.start_movement, width=10, bg="lightgreen")
        self.start_button.pack(pady=5)

        # 終了ボタン
        self.stop_button = tk.Button(root, text="ストップ", command=self.stop_movement, width=10, bg="lightpink", state=tk.DISABLED)
        self.stop_button.pack(pady=5)

    def create_firework(self):
        """キャンバスに花火のような円を描画する"""
        colors = ["red", "yellow", "blue", "green", "orange", "purple", "cyan", "white"]
        center_x, center_y = 200, 75
        particles = []

        # 20個の小さな円を生成
        for _ in range(20):
            color = random.choice(colors)
            dx = random.uniform(-5, 5)
            dy = random.uniform(-5, 5)
            p = self.canvas.create_oval(center_x-2, center_y-2, center_x+2, center_y+2, fill=color, outline=color)
            particles.append([p, dx, dy])

        # アニメーション（30フレーム分）
        for _ in range(30):
            if not self.is_running: break
            for p_info in particles:
                p, dx, dy = p_info
                self.canvas.move(p, dx, dy)
            self.root.update()
            time.sleep(0.03)

        # 花火を消去
        for p_info in particles:
            self.canvas.delete(p_info[0])

    def move_mouse(self):
        """マウスを定期的に動かすメインループ"""
        while self.is_running:
            self.create_firework()
            pyautogui.moveRel(10, 0, duration=0.2)
            pyautogui.moveRel(-10, 0, duration=0.2)
            pyautogui.press('shift')

            for _ in range(5):
                if not self.is_running:
                    break
                time.sleep(1)

    def start_movement(self):
        if not self.is_running:
            self.is_running = True
            self.label.config(text="稼働中...", fg="green")
            self.start_button.config(state=tk.DISABLED)
            self.stop_button.config(state=tk.NORMAL)
            
            # メイン画面をフリーズさせないために別スレッドで実行
            self.thread = threading.Thread(target=self.move_mouse, daemon=True)
            self.thread.start()

    def stop_movement(self):
        if self.is_running:
            self.is_running = False
            self.label.config(text="停止中", fg="red")
            self.start_button.config(state=tk.NORMAL)
            self.stop_button.config(state=tk.DISABLED)

if __name__ == "__main__":
    root = tk.Tk()
    app = MouseMoverApp(root)
    root.mainloop()

# print("開始")
# try:
#     while True:
#         current_pos = pyautogui.position()
#         pyautogui.moveRel(5, 0, duration=0.2)
#         time.sleep(10)
# except KeyboardInterrupt:
#     print("停止")