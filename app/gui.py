import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import sys
from pathlib import Path
from utils import load_settings
from main import run_outreach, OutreachAnalytics

# Default env path
ENV_PATH = Path(__file__).resolve().parents[1] / ".env"

def save_env_values(email, password, sender_name, hr_csv, resume):
    lines = []
    if ENV_PATH.exists():
        with open(ENV_PATH, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            
    env_dict = {}
    for line in lines:
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            env_dict[k] = v
            
    env_dict["EMAIL_ADDRESS"] = email
    if password.strip():
        env_dict["EMAIL_PASSWORD"] = password
    env_dict["SENDER_NAME"] = sender_name
    env_dict["SENDER_EMAIL"] = email
    env_dict["DATA_FILE"] = hr_csv
    env_dict["RESUME_FILE"] = resume
    
    with open(ENV_PATH, 'w', encoding='utf-8') as f:
        for k, v in env_dict.items():
            f.write(f"{k}={v}\n")

class StdoutRedirector:
    def __init__(self, text_widget):
        self.text_widget = text_widget
        
    def write(self, string):
        self.text_widget.config(state=tk.NORMAL)
        self.text_widget.insert(tk.END, string)
        self.text_widget.see(tk.END)
        self.text_widget.config(state=tk.DISABLED)
        
    def flush(self):
        pass

class HRAutomationApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("HR Outreach Auto-Sender")
        self.geometry("700x750")
        self.configure(bg="#f4f5f7")
        self.resizable(False, False)
        
        # Apply a flat/modern theme for ttk
        style = ttk.Style(self)
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        
        style.configure("TFrame", background="#f4f5f7")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("TLabel", background="#ffffff", font=("Segoe UI", 10))
        style.configure("Header.TLabel", background="#f4f5f7", font=("Segoe UI", 16, "bold"), foreground="#2c3e50")
        style.configure("TButton", font=("Segoe UI", 10, "bold"), padding=6)
        
        # We manually color buttons by mapping
        style.map("TButton",
            foreground=[('disabled', '#a3a3a3'), ('active', '#ffffff')],
            background=[('disabled', '#d1d5db'), ('active', '#2980b9')]
        )
        
        self._build_ui()
        self._load_initial_values()
        
        self.stop_requested = False
        self.running = False
        
    def _build_ui(self):
        main_frame = ttk.Frame(self, padding="20 20 20 20")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(main_frame, text="HR Outreach Auto-Sender", style="Header.TLabel").pack(anchor=tk.W, pady=(0, 15))
        
        # Card 1: Credentials
        cred_frame = ttk.Frame(main_frame, style="Card.TFrame", padding="15")
        cred_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(cred_frame, text="1. Email Credentials", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 10))
        
        ttk.Label(cred_frame, text="Your Name:").grid(row=1, column=0, sticky=tk.W, pady=5, padx=5)
        self.name_var = tk.StringVar()
        ttk.Entry(cred_frame, textvariable=self.name_var, width=35).grid(row=1, column=1, sticky=tk.W, pady=5)
        
        ttk.Label(cred_frame, text="Gmail Address:").grid(row=2, column=0, sticky=tk.W, pady=5, padx=5)
        self.email_var = tk.StringVar()
        ttk.Entry(cred_frame, textvariable=self.email_var, width=35).grid(row=2, column=1, sticky=tk.W, pady=5)
        
        ttk.Label(cred_frame, text="App Password:").grid(row=3, column=0, sticky=tk.W, pady=5, padx=5)
        self.pass_var = tk.StringVar()
        self.pass_entry = ttk.Entry(cred_frame, textvariable=self.pass_var, width=35, show="*")
        self.pass_entry.grid(row=3, column=1, sticky=tk.W, pady=5)
        
        self.show_pass_var = tk.BooleanVar()
        ttk.Checkbutton(cred_frame, text="Show", variable=self.show_pass_var, command=self._toggle_password).grid(row=3, column=2, padx=5)
        
        # Card 2: Files
        file_frame = ttk.Frame(main_frame, style="Card.TFrame", padding="15")
        file_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(file_frame, text="2. Files", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky=tk.W, pady=(0, 10))
        
        ttk.Label(file_frame, text="Contacts (Excel/CSV):").grid(row=1, column=0, sticky=tk.W, pady=5, padx=5)
        self.csv_var = tk.StringVar()
        ttk.Entry(file_frame, textvariable=self.csv_var, width=40, state='readonly').grid(row=1, column=1, sticky=tk.W, pady=5)
        ttk.Button(file_frame, text="Browse", command=self._browse_csv).grid(row=1, column=2, padx=5)
        
        ttk.Label(file_frame, text="Resume (PDF):").grid(row=2, column=0, sticky=tk.W, pady=5, padx=5)
        self.resume_var = tk.StringVar()
        ttk.Entry(file_frame, textvariable=self.resume_var, width=40, state='readonly').grid(row=2, column=1, sticky=tk.W, pady=5)
        ttk.Button(file_frame, text="Browse", command=self._browse_resume).grid(row=2, column=2, padx=5)
        
        # Card 3: Actions
        action_frame = ttk.Frame(main_frame, padding="5 10")
        action_frame.pack(fill=tk.X, pady=5)
        
        self.dry_run_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(action_frame, text="Dry Run Mode (Simulate Only)", variable=self.dry_run_var).pack(side=tk.LEFT, padx=10)
        
        self.test_btn = ttk.Button(action_frame, text="✉ Send Test Email", command=self._send_test)
        self.test_btn.pack(side=tk.RIGHT, padx=5)
        
        # Main controls
        control_frame = ttk.Frame(main_frame)
        control_frame.pack(fill=tk.X, pady=10)
        
        self.start_btn = ttk.Button(control_frame, text="▶ Start Automation", command=self._start_automation)
        self.start_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)
        
        self.stop_btn = ttk.Button(control_frame, text="⏹ Stop", state=tk.DISABLED, command=self._stop_automation)
        self.stop_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)
        
        # Console output
        console_frame = ttk.Frame(main_frame)
        console_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        ttk.Label(console_frame, text="Live Log Console:").pack(anchor=tk.W)
        self.console = scrolledtext.ScrolledText(console_frame, height=10, bg="#1e1e1e", fg="#00ff00", font=("Consolas", 9))
        self.console.pack(fill=tk.BOTH, expand=True)
        self.console.config(state=tk.DISABLED)
        
        # Redirect stdout
        sys.stdout = StdoutRedirector(self.console)
        
    def _toggle_password(self):
        if self.show_pass_var.get():
            self.pass_entry.config(show="")
        else:
            self.pass_entry.config(show="*")
            
    def _browse_csv(self):
        path = filedialog.askopenfilename(filetypes=[("Excel & CSV", "*.xlsx *.xls *.csv")])
        if path:
            self.csv_var.set(path)
            
    def _browse_resume(self):
        path = filedialog.askopenfilename(filetypes=[("PDF Files", "*.pdf")])
        if path:
            self.resume_var.set(path)
            
    def _load_initial_values(self):
        try:
            settings = load_settings()
            self.name_var.set(settings.sender_name)
            self.email_var.set(settings.email_address)
            self.pass_var.set(settings.email_password)
            self.csv_var.set(str(settings.data_file))
            self.resume_var.set(str(settings.resume_file))
        except Exception:
            pass

    def _prepare_settings(self, test_mode=False):
        save_env_values(
            self.email_var.get(),
            self.pass_var.get(),
            self.name_var.get(),
            self.csv_var.get(),
            self.resume_var.get()
        )
        
        # Reload fresh settings
        settings = load_settings()
        
        import dataclasses
        return dataclasses.replace(
            settings,
            dry_run=self.dry_run_var.get(),
            test_mode=test_mode,
            test_email=self.email_var.get() if test_mode else "",
            email_address=self.email_var.get(),
            email_password=self.pass_var.get(),
            sender_name=self.name_var.get(),
            sender_email=self.email_var.get(),
            data_file=Path(self.csv_var.get()),
            resume_file=Path(self.resume_var.get())
        )
        
    def _should_stop(self):
        return self.stop_requested
        
    def _set_ui_state(self, running):
        self.running = running
        state = tk.DISABLED if running else tk.NORMAL
        self.start_btn.config(state=state)
        self.test_btn.config(state=state)
        self.stop_btn.config(state=tk.NORMAL if running else tk.DISABLED)
        
    def _start_automation(self):
        if not self._validate_inputs():
            return
            
        self.stop_requested = False
        self._set_ui_state(True)
        self.console.config(state=tk.NORMAL)
        self.console.delete(1.0, tk.END)
        self.console.config(state=tk.DISABLED)
        
        settings = self._prepare_settings(test_mode=False)
        threading.Thread(target=self._run_outreach_thread, args=(settings,), daemon=True).start()
        
    def _send_test(self):
        if not self._validate_inputs():
            return
            
        self.stop_requested = False
        self._set_ui_state(True)
        self.console.config(state=tk.NORMAL)
        self.console.delete(1.0, tk.END)
        self.console.config(state=tk.DISABLED)
        
        settings = self._prepare_settings(test_mode=True)
        threading.Thread(target=self._run_outreach_thread, args=(settings,), daemon=True).start()

    def _stop_automation(self):
        self.stop_requested = True
        self.stop_btn.config(state=tk.DISABLED)
        print("\nStopping... Please wait for current email to finish.")
        
    def _validate_inputs(self):
        if not self.email_var.get() or not self.pass_var.get():
            messagebox.showerror("Error", "Email and Password are required.")
            return False
        if not Path(self.csv_var.get()).exists():
            messagebox.showerror("Error", "Selected Contacts file does not exist.")
            return False
        if not Path(self.resume_var.get()).exists():
            messagebox.showerror("Error", "Selected Resume file does not exist.")
            return False
        return True

    def _run_outreach_thread(self, settings):
        try:
            run_outreach(settings, should_stop=self._should_stop)
        except Exception as e:
            print(f"Error during run: {e}")
        finally:
            self.after(0, lambda: self._set_ui_state(False))

if __name__ == "__main__":
    app = HRAutomationApp()
    app.mainloop()
