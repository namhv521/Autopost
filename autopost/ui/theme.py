"""Light, friendly Tkinter theme shared by the Autopost workspace."""
from tkinter import ttk

BG = "#F3F6FA"
PANEL = "#FFFFFF"
CARD = "#FFFFFF"
SIDEBAR = "#F7F9FC"
FIELD = "#F8FAFD"
TEXT = "#1E2A38"
MUTED = "#5F6B7A"
DISABLED = "#9AA6B5"
BORDER = "#D9E0EA"
BUTTON = "#EDF1F7"
HOVER = "#E0E7F1"
SELECTED = "#DDF3ED"
ACCENT = "#0E8A75"
ON_ACCENT = "#FFFFFF"
ERROR = "#C0445A"
WARNING = "#B7791F"
SUCCESS = "#14803B"

_FONT = "Segoe UI"


def apply_theme(root):
    root.configure(background=BG)
    root.option_add("*Font", (_FONT, 10))
    root.option_add("*Background", PANEL)
    root.option_add("*Foreground", TEXT)
    root.option_add("*SelectBackground", SELECTED)
    root.option_add("*SelectForeground", TEXT)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(_FONT, 10), background=PANEL, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=PANEL, darkcolor=PANEL,
                    focuscolor=ACCENT, selectbackground=SELECTED, selectforeground=TEXT)

    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Card.TFrame", background=CARD, borderwidth=1, relief="solid",
                    bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD)
    style.configure("Soft.TFrame", background="#EEF3F9")
    style.configure("Sidebar.TFrame", background=SIDEBAR)

    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Panel.TLabel", background=PANEL)
    style.configure("Hint.TLabel", background=PANEL, foreground=MUTED)
    style.configure("Error.TLabel", background=PANEL, foreground=ERROR)
    style.configure("Success.TLabel", background=PANEL, foreground=SUCCESS)
    style.configure("Section.TLabel", background=PANEL, font=(_FONT, 18, "bold"))
    style.configure("Title.TLabel", background=PANEL, font=(_FONT, 24, "bold"))
    style.configure("Subtitle.TLabel", background=PANEL, font=(_FONT, 10))
    style.configure("Field.TLabel", background=PANEL, font=(_FONT, 10, "bold"))
    style.configure("CardTitle.TLabel", background=CARD, font=(_FONT, 12, "bold"))
    style.configure("CardValue.TLabel", background=CARD, font=(_FONT, 22, "bold"))
    style.configure("CardHint.TLabel", background=CARD, foreground=MUTED, font=(_FONT, 9))
    style.configure("Accent.TLabel", background=PANEL, foreground=ACCENT, font=(_FONT, 10, "bold"))
    style.configure("Pill.TLabel", background=SELECTED, foreground=ACCENT, font=(_FONT, 10, "bold"),
                    padding=(10, 5))
    style.configure("Brand.TLabel", background=SIDEBAR, foreground=ACCENT, font=(_FONT, 21, "bold"))
    style.configure("BrandSub.TLabel", background=SIDEBAR, foreground=MUTED, font=(_FONT, 9))
    style.configure("SidebarSection.TLabel", background=SIDEBAR, foreground=DISABLED,
                    font=(_FONT, 8, "bold"))
    style.configure("SidebarTip.TLabel", background=SIDEBAR, foreground=MUTED,
                    font=(_FONT, 8), wraplength=150, justify="left")

    style.configure("TButton", background=BUTTON, foreground=TEXT, borderwidth=1,
                    bordercolor=BORDER, lightcolor=BUTTON, darkcolor=BUTTON,
                    padding=(14, 9), relief="flat", anchor="center")
    style.map("TButton",
              background=[("disabled", FIELD), ("pressed", SELECTED), ("active", HOVER)],
              foreground=[("disabled", DISABLED)],
              bordercolor=[("focus", ACCENT), ("disabled", BORDER)])
    style.configure("Action.TButton", background=ACCENT, foreground=ON_ACCENT,
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                    font=(_FONT, 10, "bold"), padding=(16, 9))
    style.map("Action.TButton",
              background=[("disabled", BUTTON), ("pressed", "#0B6F5E"), ("active", "#12A28A")],
              foreground=[("disabled", DISABLED)],
              bordercolor=[("disabled", BORDER), ("focus", TEXT)])

    style.configure("Danger.TButton", background="#FBEDEF", foreground=ERROR,
                    bordercolor="#F3CBD2", lightcolor="#FBEDEF", darkcolor="#FBEDEF")
    style.map("Danger.TButton",
              background=[("disabled", FIELD), ("pressed", "#F2C7CE"), ("active", "#F7DBE0")],
              foreground=[("disabled", DISABLED)])

    style.configure("TEntry", fieldbackground=FIELD, insertcolor=TEXT, padding=(9, 7),
                    bordercolor=BORDER, borderwidth=1)
    style.map("TEntry",
              fieldbackground=[("readonly", FIELD), ("disabled", PANEL)],
              foreground=[("readonly", MUTED), ("disabled", DISABLED)],
              bordercolor=[("focus", ACCENT)])
    style.configure("TCombobox", fieldbackground=FIELD, padding=(9, 7), bordercolor=BORDER)
    style.map("TCombobox", fieldbackground=[("disabled", PANEL)],
              foreground=[("disabled", DISABLED)],
              bordercolor=[("focus", ACCENT)])
    style.configure("TNotebook", background=BG, bordercolor=BORDER, borderwidth=1)
    style.configure("TNotebook.Tab", padding=(18, 10), background=BUTTON, foreground=MUTED,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
    style.map("TNotebook.Tab",
              background=[("selected", PANEL), ("active", HOVER)],
              foreground=[("selected", ACCENT), ("active", TEXT)])

    for name in ("TRadiobutton", "TCheckbutton", "Panel.TCheckbutton"):
        style.configure(name, background=PANEL, indicatorbackground=FIELD,
                        indicatorforeground=ACCENT, padding=(0, 6))
        style.map(name, background=[("active", PANEL)],
                  indicatorbackground=[("selected", SELECTED)],
                  foreground=[("disabled", DISABLED)])

    style.layout("Nav.TRadiobutton", style.layout("TButton"))
    style.configure("Nav.TRadiobutton", background=SIDEBAR, foreground=MUTED,
                    bordercolor=SIDEBAR, lightcolor=SIDEBAR, darkcolor=SIDEBAR,
                    anchor="w", padding=(16, 11), font=(_FONT, 11))
    style.map("Nav.TRadiobutton",
              background=[("selected", SELECTED), ("active", "#E9EEF6")],
              foreground=[("selected", ACCENT), ("active", TEXT)],
              bordercolor=[("focus", ACCENT)])

    style.configure("Treeview", rowheight=38, background=PANEL, fieldbackground=PANEL,
                    borderwidth=0)
    style.map("Treeview", background=[("selected", SELECTED)], foreground=[("selected", TEXT)])
    style.configure("Treeview.Heading", background="#F3F6FA", foreground=MUTED,
                    font=(_FONT, 9, "bold"), padding=(8, 8), relief="flat",
                    bordercolor=BORDER, borderwidth=1)
    style.map("Treeview.Heading", background=[("active", HOVER)])

    style.configure("Vertical.TScrollbar", background=BUTTON, troughcolor=FIELD,
                    arrowcolor=MUTED, borderwidth=0, relief="flat")
    style.map("Vertical.TScrollbar", background=[("pressed", SELECTED), ("active", HOVER)])
    style.configure("Horizontal.TScrollbar", background=BUTTON, troughcolor=FIELD,
                    arrowcolor=MUTED, borderwidth=0, relief="flat")
    style.map("Horizontal.TScrollbar", background=[("pressed", SELECTED), ("active", HOVER)])