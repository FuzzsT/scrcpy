"""PC screen/window and VLC playlist streaming dialog."""
from pathlib import Path
import os
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import webbrowser
from aio_discovery import local_scopes
from aio_stream import (PROFILES, executable, install_ffmpeg, windows, audio_devices,
                        StreamSession)
from aio_apps import android_user
from aio_ui import ScrollPage

MODES = ('Desktop','Window / Chrome / VLC','VLC playlist')
NO_AUDIO = 'No audio (video only)'


class StreamDialog:
    def __init__(self, app, root_path, data_path, make_log):
        self.app, self.root_path, self.data_path = app, root_path, data_path
        self.make_log = make_log
        self.session = None
        self.busy = False
        self.closed = False
        self.scopes = []
        self.windows = []
        self.ffmpeg = executable('ffmpeg', root_path, data_path)
        self.vlc = executable('vlc', root_path, data_path)
        self.mode = tk.StringVar(value=MODES[0])
        self.profile = tk.StringVar(value='720p / 30 fps')
        self.audio = tk.StringVar(value=NO_AUDIO)
        self.playlist = tk.StringVar(value='')
        self.url = tk.StringVar(value='')
        self.status = tk.StringVar(value='Choose a source and your LAN adapter.')
        self.win = tk.Toplevel(app.root)
        self.win.title('PC → Android TV | Live streaming')
        self.win.geometry('820x680')
        self.win.minsize(700,500)
        self.win.transient(app.root)
        self.win.protocol('WM_DELETE_WINDOW',self.hide)
        page = ScrollPage(self.win)
        page.pack(fill='both',expand=True)
        outer = page.content
        ttk.Label(outer,text='Live stream to TV',font=('Segoe UI',18,'bold')).pack(anchor='w')
        ttk.Label(outer,text='VLC on Android TV receives a local HTTP MPEG-TS stream. Select your Android TV in the main window.',wraplength=725).pack(anchor='w',pady=(3,8))
        source = ttk.LabelFrame(outer,text='Source',padding=9)
        source.pack(fill='x')
        source.columnconfigure(1,weight=1)
        ttk.Label(source,text='Mode').grid(row=0,column=0,sticky='w',padx=(0,8),pady=3)
        self.mode_box=ttk.Combobox(source,state='readonly',values=MODES,textvariable=self.mode)
        self.mode_box.grid(row=0,column=1,columnspan=2,sticky='ew',pady=3)
        self.mode_box.bind('<<ComboboxSelected>>',lambda _e:self.update_controls())
        self.window_label=ttk.Label(source,text='Window')
        self.window_label.grid(row=1,column=0,sticky='w',pady=3)
        self.window_box=ttk.Combobox(source,state='readonly')
        self.window_box.grid(row=1,column=1,sticky='ew',pady=3)
        self.window_reload=ttk.Button(source,text='Refresh windows',command=self.load_windows)
        self.window_reload.grid(row=1,column=2,padx=(5,0))
        self.file_label=ttk.Label(source,text='Video / playlist')
        self.file_label.grid(row=2,column=0,sticky='w',pady=3)
        self.file_entry=ttk.Entry(source,textvariable=self.playlist,state='readonly')
        self.file_entry.grid(row=2,column=1,sticky='ew',pady=3)
        self.file_button=ttk.Button(source,text='Browse...',command=self.choose_playlist)
        self.file_button.grid(row=2,column=2,padx=(5,0))
        ttk.Label(source,text='Quality target').grid(row=3,column=0,sticky='w',pady=3)
        self.profile_box=ttk.Combobox(source,state='readonly',values=list(PROFILES),textvariable=self.profile)
        self.profile_box.grid(row=3,column=1,columnspan=2,sticky='ew',pady=3)
        self.audio_label=ttk.Label(source,text='Capture audio')
        self.audio_label.grid(row=4,column=0,sticky='w',pady=3)
        self.audio_box=ttk.Combobox(source,state='readonly',values=[NO_AUDIO],textvariable=self.audio)
        self.audio_box.grid(row=4,column=1,sticky='ew',pady=3)
        self.audio_reload=ttk.Button(source,text='Detect audio',command=self.load_audio)
        self.audio_reload.grid(row=4,column=2,padx=(5,0))
        ttk.Label(source,text='Screen audio requires Stereo Mix / loopback input. VLC playlist mode includes source audio.',wraplength=690).grid(row=5,column=0,columnspan=3,sticky='w',pady=(4,0))
        runtime=ttk.LabelFrame(outer,text='Runtime',padding=7)
        runtime.pack(fill='x',pady=(7,0))
        self.runtime_status=tk.StringVar()
        ttk.Label(runtime,textvariable=self.runtime_status,wraplength=700).pack(anchor='w')
        row=ttk.Frame(runtime)
        row.pack(fill='x')
        self.ffmpeg_button=ttk.Button(row,text='Select FFmpeg',command=lambda:self.choose_exe('ffmpeg'))
        self.ffmpeg_button.pack(side='left',padx=(0,3))
        self.install_button=ttk.Button(row,text='Download FFmpeg',command=self.install)
        self.install_button.pack(side='left',padx=(0,3))
        self.vlc_button=ttk.Button(row,text='Select VLC',command=lambda:self.choose_exe('vlc'))
        self.vlc_button.pack(side='left')
        ttk.Button(row,text='Get VLC',command=lambda:webbrowser.open('https://www.videolan.org/vlc/')).pack(side='left',padx=3)
        target=ttk.LabelFrame(outer,text='Local TV stream',padding=8)
        target.pack(fill='x',pady=(7,0))
        net=ttk.Frame(target)
        net.pack(fill='x')
        self.adapter=ttk.Combobox(net,state='readonly')
        self.adapter.pack(side='left',fill='x',expand=True)
        self.net_reload=ttk.Button(net,text='Reload LAN',command=self.load_scopes)
        self.net_reload.pack(side='left',padx=(5,0))
        actions=ttk.Frame(target)
        actions.pack(fill='x',pady=5)
        self.start_button=ttk.Button(actions,text='Start & open on selected TV',command=self.start,style='Primary.TButton')
        self.start_button.pack(side='left')
        self.stop_button=ttk.Button(actions,text='Stop',command=self.stop,state='disabled')
        self.stop_button.pack(side='left',padx=5)
        self.open_button=ttk.Button(actions,text='Open on TV again',command=self.open_tv,state='disabled')
        self.open_button.pack(side='left')
        self.copy_button=ttk.Button(actions,text='Copy URL',command=self.copy,state='disabled')
        self.copy_button.pack(side='left',padx=5)
        ttk.Entry(target,textvariable=self.url,state='readonly').pack(fill='x')
        ttk.Label(target,textvariable=self.status,wraplength=700).pack(anchor='w',pady=(4,0))
        bottom=ttk.Frame(outer)
        bottom.pack(fill='x',pady=(8,0))
        ttk.Button(bottom,text='Chrome native Cast / VLC Renderer',command=self.native_cast).pack(side='left')
        ttk.Button(bottom,text='Open stream log',command=self.open_log).pack(side='left',padx=5)
        ttk.Button(bottom,text='Hide',command=self.hide).pack(side='right')
        self.last_log=None
        self.update_controls()
        self.load_windows()
        self.load_scopes()
        self.tick()

    def hide(self):
        self.win.withdraw()

    def show(self):
        self.win.deiconify()
        self.win.lift()

    def select_mode(self, mode):
        if mode in MODES and not self.busy and self.session is None:
            self.mode.set(mode)
            self.update_controls()
            if mode == MODES[1]:
                self.load_windows()

    def update_controls(self):
        active=self.session is not None
        free=not self.busy and not active
        mode=self.mode.get()
        for widgets, visible in (
                ((self.window_label,self.window_box,self.window_reload), mode==MODES[1]),
                ((self.file_label,self.file_entry,self.file_button), mode==MODES[2]),
                ((self.audio_label,self.audio_box,self.audio_reload), mode!=MODES[2])):
            for widget in widgets:
                widget.grid() if visible else widget.grid_remove()
        for widget in (self.mode_box,self.profile_box,self.adapter):
            widget.configure(state='readonly' if free else 'disabled')
        for widget in (self.ffmpeg_button,self.install_button,self.vlc_button,self.net_reload):
            widget.configure(state='normal' if free else 'disabled')
        self.window_box.configure(state='readonly' if free and mode==MODES[1] else 'disabled')
        self.window_reload.configure(state='normal' if free and mode==MODES[1] else 'disabled')
        self.file_button.configure(state='normal' if free and mode==MODES[2] else 'disabled')
        self.audio_box.configure(state='readonly' if free and mode!=MODES[2] else 'disabled')
        self.audio_reload.configure(state='normal' if free and mode!=MODES[2] and self.ffmpeg else 'disabled')
        self.start_button.configure(state='normal' if free and self.scopes else 'disabled')
        self.stop_button.configure(state='normal' if active and not self.busy else 'disabled')
        self.open_button.configure(state='normal' if active and not self.busy else 'disabled')
        self.copy_button.configure(state='normal' if active else 'disabled')
        self.runtime_status.set(f"FFmpeg: {'found' if self.ffmpeg else 'not installed'} | VLC PC: {'found' if self.vlc else 'not installed'} | VLC Android: install separately")

    def set_busy(self, busy):
        self.busy=busy
        if not self.closed:
            self.update_controls()

    def load_scopes(self):
        if self.busy or self.session:
            return
        self.set_busy(True)
        def done(rows):
            self.scopes=rows
            self.adapter.configure(values=[s.label for s in rows])
            if rows:
                self.adapter.current(0)
                self.status.set('Select the adapter on the same LAN as your TV.')
            else:
                self.status.set('No connected private IPv4 adapter found.')
        self.app.submit('Stream LAN adapters',local_scopes,done,lambda:self.set_busy(False))

    def load_windows(self):
        try:
            self.windows=windows()
            self.window_box.configure(values=[f'{w.title} [{w.hwnd}]' for w in self.windows])
            if self.windows:
                self.window_box.current(0)
        except OSError as exc:
            self.app.log(f'Capture windows: {exc}')

    def choose_playlist(self):
        path=filedialog.askopenfilename(parent=self.win,title='Choose VLC video / playlist',filetypes=[('Media and playlists','*.m3u *.m3u8 *.xspf *.pls *.mp4 *.mkv *.avi *.mov *.ts *.webm *.mp3'),('All files','*.*')])
        if path:
            self.playlist.set(path)

    def choose_exe(self,name):
        path=filedialog.askopenfilename(parent=self.win,title=f'Select {name}.exe',filetypes=[('Executable','*.exe')])
        if path:
            p=Path(path)
            if p.name.lower()!=name+'.exe':
                messagebox.showerror('Runtime',f'Select {name}.exe',parent=self.win)
                return
            setattr(self,name,p)
            self.update_controls()

    def install(self):
        if self.busy or self.session:
            return
        if not messagebox.askyesno('FFmpeg','Download the pinned FFmpeg Windows x64 archive (~93 MB), verify SHA-256 and install it in your local Scrcpy AIO data folder?',parent=self.win):
            return
        self.set_busy(True)
        self.status.set('Downloading and verifying FFmpeg...')
        def done(path):
            self.ffmpeg=path
            self.status.set('Verified FFmpeg installed.')
        self.app.submit('Install FFmpeg',lambda:install_ffmpeg(self.data_path),done,lambda:self.set_busy(False))

    def load_audio(self):
        if not self.ffmpeg or self.busy or self.session:
            return
        self.set_busy(True)
        def done(names):
            self.audio_box.configure(values=[NO_AUDIO,*names])
            self.audio.set(NO_AUDIO)
            self.status.set(f'{len(names)} audio capture inputs. Select Stereo Mix or a loopback device explicitly.')
        self.app.submit('Capture audio devices',lambda:audio_devices(self.ffmpeg),done,lambda:self.set_busy(False))

    def start(self):
        if self.busy or self.session:
            return
        mode=self.mode.get()
        exe=self.vlc if mode==MODES[2] else self.ffmpeg
        if not exe:
            self.status.set('Select or install VLC / FFmpeg first.')
            return
        index=self.adapter.current()
        if not 0<=index<len(self.scopes):
            self.status.set('Select the PC LAN adapter.')
            return
        address=str(self.scopes[index].address)
        hwnd=None
        playlist=None
        if mode==MODES[1]:
            i=self.window_box.current()
            if not 0<=i<len(self.windows):
                self.status.set('Refresh and select an application window first.')
                return
            hwnd=self.windows[i].hwnd
        if mode==MODES[2]:
            playlist=Path(self.playlist.get())
            if not self.playlist.get() or not playlist.is_file():
                self.status.set('Select a video or playlist file first.')
                return
        audio='' if self.audio.get()==NO_AUDIO else self.audio.get()
        profile=self.profile.get()
        logfile=self.make_log('logs','pc-stream','.log')
        self.last_log=logfile
        self.set_busy(True)
        self.status.set('Starting the encoder and LAN relay...')
        def done(session):
            self.session=session
            self.url.set(session.relay.url)
            self.status.set('Stream started; waiting for media packets. Open VLC on the selected TV.')
            self.open_tv(allow_busy=True)
        self.app.submit('Start PC stream',lambda:StreamSession(exe,address,profile,logfile,mode=mode,window=hwnd,audio=audio,playlist=playlist),done,lambda:self.set_busy(False))

    def open_tv(self, allow_busy=False):
        if not self.session or (self.busy and not allow_busy):
            return
        rows=self.app.selected()
        if not rows:
            self.status.set('No TV selected. Copy the URL and open it as a network stream in Android VLC.')
            return
        url=self.session.relay.url
        def task(d):
            user=android_user(self.app.run(self.app.adb,['-s',d,'shell','am','get-current-user']))
            base=['-s',d,'shell','am','start','--user',user,'-a','android.intent.action.VIEW','-d',url]
            for mime in (['-t','video/mp2t'],[]):
                try:
                    result=self.app.run(self.app.adb,base+mime+['-p','org.videolan.vlc'],include_stderr=True)
                    if 'Error:' not in result and 'Exception' not in result and 'unable to resolve' not in result.lower():
                        return 'VLC receiver launch requested'
                except RuntimeError:
                    continue
            raise RuntimeError('Android VLC did not accept the stream. Install VLC and open the URL manually as a network stream.')
        for d in rows:
            self.app.submit(f'{d} TV receiver',lambda d=d:task(d))

    def stop(self):
        if self.busy or not self.session:
            return
        self.set_busy(True)
        session=self.session
        self.app.submit('Stop PC stream',session.stop,lambda _v:self.clear(),lambda:self.set_busy(False))

    def clear(self):
        self.session=None
        self.url.set('')
        self.status.set('Stream stopped.')
        self.update_controls()

    def tick(self):
        if self.closed:
            return
        if self.session and not self.busy:
            code=self.session.process.poll()
            if code is not None:
                self.app.log(f'PC stream ended ({code}); log: {self.last_log}')
                self.stop()
            else:
                size,clients,last=self.session.relay.stats()
                if last and time.monotonic()-last<5:
                    self.status.set(f'Live | {size/1e6:.1f} MB received | {clients} TV(s) connected')
                else:
                    self.status.set(f'Waiting for media packets | {clients} connected | check encoder/playlist log')
        self.win.after(700,self.tick)

    def copy(self):
        if self.url.get():
            self.win.clipboard_clear()
            self.win.clipboard_append(self.url.get())

    def open_log(self):
        if self.last_log and self.last_log.is_file():
            try:
                os.startfile(str(self.last_log))
            except OSError as exc:
                self.app.log(exc)
        else:
            self.app.log('No stream log yet.')

    def native_cast(self):
        messagebox.showinfo('Native casting','Chrome: open its menu, choose Cast, select the Chromecast/Google Cast receiver and tab or screen. VLC: Playback → Renderer → select a compatible Chromecast receiver. These are native options for a currently playing tab or playlist; both require a compatible receiver. Otherwise use this LAN stream.',parent=self.win)

    def close_for_app(self):
        if self.busy:
            return False
        if self.session:
            if not messagebox.askyesno('Live stream','Stop the live PC-to-TV stream and close AIO?',parent=self.app.root):
                return False
            try:
                self.session.stop()
            except Exception as exc:
                self.app.log(f'Stop stream: {exc}')
                return False
        self.closed=True
        self.win.destroy()
        return True
