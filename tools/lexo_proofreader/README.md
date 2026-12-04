# Lexo Proofreader — ဘေးချင်းယှဉ် PDF & Word (`.docx`) စာပြင်စနစ်

**Lexo Proofreader** သည် Lexo မှ Save As လုပ်ထားသော `.pdf` ဖိုင်နှင့် OCR ထုတ်ထားသော `.txt` / `.md` ဖိုင်နှစ်ခုကို တိုက်ရိုက် Import လုပ်ပြီး **ဘယ်ဘက်တွင် PDF စာမျက်နှာ၊ ညာဘက်တွင် Word ပုံစံ စာပြင်စနစ်** ဖြင့် ယှဉ်ကြည့်ပြင်ဆင်ကာ **Microsoft Word (`.docx`)** ဖိုင် ထုတ်ယူနိုင်သော သီးသန့် Desktop App (PySide6) ဖြစ်ပါသည်။

---

## ၁။ ဖွင့်သုံးနည်း နှင့် သီးသန့် Folder ခွဲသုံးနည်း (Standalone Portable Guide)

### (က) လက်ရှိ Lexo Repo ထဲမှာပဲ တန်းဖွင့်သုံးနည်း
- Project root ထဲရှိ **`LexoProofreader.bat`** (သို့မဟုတ် `tools/lexo_proofreader/LexoProofreader.bat`) ကို Double-click နှိပ်၍ တန်းဖွင့်နိုင်ပါသည်။
- Terminal မှ ဖွင့်လိုပါက —
  ```bash
  .\.venv\Scripts\python.exe -m tools.lexo_proofreader
  ```

### (ခ) သီးသန့် App အနေနဲ့ တခြားစက်/တခြားသူကို ခွဲပေးသုံးနည်း
တခြားကွန်ပျူတာမှာ Lexo တစ်ခုလုံး Install လုပ်စရာမလိုဘဲ **`tools/lexo_proofreader/` Folder တစ်ခုတည်းကိုပဲ Copy (သို့) Zip လုပ်ပြီး ပေးလိုက်ရုံနဲ့** သီးသန့် အသုံးပြုနိုင်ပါသည်။

**Folder ထဲမှာ ပါဝင်သော ဖိုင်များ:**
```text
lexo_proofreader/
├── setup_standalone.bat      # ပထမဆုံးအကြိမ် Install လုပ်ရန် (၁ ကြိမ်သာနှိပ်ရန်)
├── LexoProofreader.bat       # App ဖွင့်ရန် Double-click ခလုတ်
├── run.py                    # Standalone Python entry point
├── requirements.txt          # လိုအပ်သော Python library ၄ ခု
├── README.md                 # မြန်မာဘာသာ လမ်းညွှန်
└── (*.py app modules)
```

**တခြားစက်တွင် စတင်အသုံးပြုနည်း (Windows):**
1. စက်ထဲတွင် **Python 3.11+** ရှိရပါမည် ([python.org](https://www.python.org/downloads/) မှ Install လုပ်ချိန် **"Add Python to PATH"** ကို အမှန်ခြစ်ပေးပါ)။
2. **`lexo_proofreader`** folder ကို ဖွင့်ပြီး **`setup_standalone.bat`** ကို **တစ်ကြိမ်သာ** Double-click နှိပ်ပါ (လိုအပ်သော `PySide6`, `PyMuPDF`, `python-docx`, `platformdirs` တို့ကို `.venv` ထဲ အလိုအလျောက် သွင်းပေးပါမည်)။
3. Install ပြီးသွားပါက နောက်ပိုင်း အချိန်မရွေး **`LexoProofreader.bat`** ကို Double-click နှိပ်၍ တန်းဖွင့်သုံးနိုင်ပါပြီ။

**macOS / Linux တွင် သီးသန့် Run နည်း:**
```bash
cd lexo_proofreader
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

> **မှတ်ချက် — `🚀 Lexo GUI` ခလုတ်**: Toolbar ညာဘက်ခြမ်းရှိ **`🚀 Lexo GUI`** (သို့မဟုတ် `File -> 🚀 Open Lexo GUI`) ကို နှိပ်၍ မူရင်း Lexo OCR Desktop App ကိုလည်း တိုက်ရိုက်ဖွင့်နိုင်ပါသည် (Lexo OCR Install လုပ်ထားသော စက်များတွင် အလုပ်လုပ်ပါသည်)။

---

## ၂။ PDF နှင့် OCR ဖိုင် Import လုပ်ခြင်း (Auto Page Sync)

1. App ပွင့်လာပါက Toolbar ပေါ်ရှိ **`📂 Import PDF + OCR`** (`Ctrl+N`) ကို နှိပ်ပါ။
2. **PDF ဖိုင်** (`.pdf`) နှင့် **OCR ဖိုင်** (`.txt` သို့မဟုတ် `.md`) ကို ရွေးပေးပါ။
   - PDF ဖိုင်နှင့် Folder တစ်ခုတည်းတွင် နာမည်တူ `.txt` / `.md` ရှိပါက အလိုအလျောက် ဖြည့်ပေးပါသည်။
3. **`Import & Start`** ကို နှိပ်လိုက်သည်နှင့် —
   - Lexo `.txt` ၏ `--- Page N ---` နှင့် `.md` ၏ `## Page N` (YAML frontmatter ဖယ်ရှားပြီး) အမှတ်အသားများအတိုင်း **PDF စာမျက်နှာ ၁၊ ၂၊ ၃...** နှင့် အလိုအလျောက် တွဲပေးပါမည်။

---

## ၃။ ဘေးချင်းယှဉ် စာပြင်ခြင်း (Side-by-Side Editing)

### ဘယ်ဘက် PDF Viewer
- **Zoom In / Out**: `+`, `−` ခလုတ်များ၊ `Ctrl + +` / `Ctrl + -` သို့မဟုတ် **`Ctrl + Mouse Wheel`**။
- **Fit Width / Fit Page**: စာမျက်နှာအကျယ် သို့မဟုတ် စာမျက်နှာတစ်ခုလုံး ကိုက်ညီအောင် ချိန်နိုင်ပါသည်။
- **Drag-to-Pan**: Zoom ချဲ့ထားချိန် Mouse ဖြင့် ဆွဲရွှေ့ကြည့်နိုင်ပါသည်။

### ညာဘက် Word-style Rich Text Editor
- **စာသားပုံစံ (Formatting)**:
  - **Style**: Normal, Heading 1, Heading 2, Heading 3
  - **Font & Size**: Default **`Pyidaungsu 12pt`** (ကြိုက်ရာ Font/Size ပြောင်းနိုင်သည်)
  - **Bold** (`Ctrl+B`), *Italic* (`Ctrl+I`), <u>Underline</u> (`Ctrl+U`)
  - **Alignment**: Left, Center, Right, Justify
  - **Lists**: Bullet List (`• List`), Numbered List (`1. List`)
  - **Undo / Redo** (`Ctrl+Z` / `Ctrl+Y`)
  - **`Pyidaungsu 12`** ခလုတ်: အခြားနေရာမှ Copy/Paste လုပ်ထားသော စာသားများ Font မညီပါက တစ်ချက်တည်း `Pyidaungsu 12pt` ပြန်ညှိပေးသည်။
- **⭐ Quick Style / Header Presets (`Ctrl+1` – `Ctrl+9`)**:
  - Editor အပေါ်ရှိ **⭐ Styles Bar** တွင် အသုံးများသော စာအုပ်စတိုင်များ (`အခန်းခေါင်းစီး (H1)`, `ခေါင်းစီးခွဲ (H2)`, `ခေါင်းစီးငယ် (H3)`, `ပါဠိ / ဂါထာ`, `စာကိုယ် (Justify)`) ကို 1-click (သို့မဟုတ် `Ctrl+1` မှ `Ctrl+9`) ဖြင့် ချက်ချင်း ပြောင်းသုံးနိုင်ပါသည်။
  - **`+ Save Style`**: မိမိစိတ်ကြိုက် ပြင်ဆင်ထားသော စာသားပုံစံ (Heading, Font, Size, Bold/Italic/Underline, Alignment) ကို အမည်ပေး၍ အမြဲတမ်း မှတ်ထားနိုင်ပြီး Project အားလုံးတွင် ပြန်သုံးနိုင်ပါသည်။
  - **`⚙ Manage`**: မှတ်ထားသော Style များကို ပြင်ဆင်ခြင်း၊ အစီအစဉ်ပြောင်းခြင်း၊ ဖျက်ခြင်းနှင့် မူလအတိုင်း ပြန်ထားခြင်းများ ပြုလုပ်နိုင်ပါသည်။
- **Find & Replace (`Ctrl+H` / `Ctrl+F`)**:
  - လက်ရှိစာမျက်နှာတွင် ရှာဖွေ/အစားထိုးနိုင်သည့်အပြင် **`Replace All (တစ်အုပ်လုံး)`** ဖြင့် စာအုပ်တစ်အုပ်လုံးရှိ OCR စာလုံးပေါင်းအမှားများကို Formatting မပျက်ဘဲ တစ်ချက်တည်း ပြင်နိုင်ပါသည်။
- **စာမျက်နှာ ကူးပြောင်းခြင်း & မှတ်သားခြင်း**:
  - `◀ Prev` / `Next ▶` သို့မဟုတ် Shortcut **`Alt+Left` / `Alt+Right`** (`Ctrl+PgUp` / `Ctrl+PgDown`)
  - **`✓ Mark Page Done`** (`Ctrl+D`): ပြင်ပြီးသော စာမျက်နှာများကို မှတ်ထားနိုင်ပြီး ဘယ်ဘက် Pages Sidebar တွင် `✓` အမှတ်အသားနှင့် စုစုပေါင်း Progress (`Done: X / N`) ကို ပြသပေးပါသည်။

---

## ၄။ Save / Open Project & Auto-save စနစ်

လုပ်လက်စ စာအုပ်အများအပြားကို အချိန်မရွေး သိမ်းဆည်းပြီး ပြန်လည်ဆက်လက်လုပ်ဆောင်နိုင်ပါသည်။

- **Auto-save**: စာရိုက်နေစဉ် ၂ စက္ကန့်အတွင်း၊ စာမျက်နှာပြောင်းတိုင်းနှင့် App ပိတ်တိုင်း `.lexoproof.json` ဖိုင်အဖြစ် အလိုအလျောက် သိမ်းပေးပါသည်။
- **Auto-resume**: App ကို ပိတ်ပြီး နောက်တစ်ကြိမ် ပြန်ဖွင့်ပါက နောက်ဆုံးလုပ်လက်စ Project နှင့် နောက်ဆုံးရောက်ခဲ့သော စာမျက်နှာသို့ အလိုအလျောက် ပြန်ဖွင့်ပေးပါသည်။
- **Save Project (`Ctrl+S`) / Save Project As... (`Ctrl+Shift+S`)**: မိမိနှစ်သက်ရာ Folder နှင့် ဖိုင်အမည်ဖြင့် `.lexoproof.json` သိမ်းထားနိုင်ပါသည်။
- **📚 Projects / Recent (`Ctrl+Shift+O`)**: လုပ်လက်စ Project အားလုံး၏ ပြီးစီးမှုရာခိုင်နှုန်း၊ နောက်ဆုံးရောက်ခဲ့သော စာမျက်နှာနှင့် သိမ်းထားသည့်အချိန်ကို တစ်နေရာတည်းတွင် ကြည့်ရှုပြီး Double-click နှိပ်၍ ချက်ချင်း ပြန်ဖွင့်နိုင်ပါသည်။
- **File Menu**: `File -> Recent Projects` မှလည်း နောက်ဆုံးလုပ်ထားသော Project ၁၀ ခုကို 1-click ဖြင့် အမြန်ပြောင်းဖွင့်နိုင်ပါသည်။

---

## ၅။ စာမျက်နှာနံပါတ်တပ်ခြင်း (PDF Offset & Chapter-Start Hide)

စာအုပ်ပုံနှိပ်စနစ်အတိုင်း PDF စာမျက်နှာနှင့် ပုံနှိပ်စာမျက်နှာ မတူညီသည့် စာအုပ်များ (ဥပမာ - PDF Page 23 တွင်မှ ပုံနှိပ်စာမျက်နှာ `၁` စတင်ခြင်း) အတွက် အထူးထည့်သွင်းထားပါသည်။

1. ပုံနှိပ်စာမျက်နှာ `၁` စတင်မည့် PDF စာမျက်နှာ (ဥပမာ - PDF 23) သို့ သွားပြီး Toolbar ပေါ်ရှိ **`# Page Numbers`** ခလုတ်ကို နှိပ်ပါ။
2. **စတင်မည့် PDF စာမျက်နှာ** (ဥပမာ `23`) နှင့် **စတင်မည့် ပုံနှိပ်နံပါတ်** (ဥပမာ `1`) ကို သတ်မှတ်ပါ။
   - PDF 1–22 ကို အလွတ်ထားပြီး PDF 23 မှစ၍ နောက်ဆုံးစာမျက်နှာအထိ အစဉ်အတိုင်း အော်တိုနံပါတ်တပ်ပေးပါမည်။
3. **ဂဏန်းပုံစံ** နှင့် **Word တွင် ထားမည့်နေရာ** ကို ရွေးချယ်နိုင်ပါသည် —
   - ဂဏန်းပုံစံ: **မြန်မာဂဏန်း (`၁၊ ၂၊ ၃...`)** သို့မဟုတ် **အင်္ဂလိပ်ဂဏန်း (`1, 2, 3...`)**
   - နေရာ: **Header ထိပ်အလယ်**, **Footer အောက်အလယ်**, **Header ဘယ်/ညာ တစ်လှည့်စီ**, **Footer ဘယ်/ညာ တစ်လှည့်စီ**, သို့မဟုတ် **နံပါတ်မတပ်**
4. **အခန်းအစ စာမျက်နှာတွင် နံပါတ်ဖျောက်ခြင်း (`🚫 Hide #`)**:
   - အခန်းအစ စာမျက်နှာ (ဥပမာ - PDF 23) တွင် Toolbar ပေါ်ရှိ **`🚫 Hide #`** ခလုတ်ကို နှိပ်ထားပါက ထိုစာမျက်နှာတွင် Word ထုတ်သောအခါ နံပါတ်အလွတ်ဖြစ်နေမည်ဖြစ်ပြီး၊ နောက်စာမျက်နှာ (PDF 24) တွင် **`၂`** မှစ၍ အစဉ်အတိုင်း ဆက်တပ်သွားပါမည်။
   - ဘယ်ဘက် Pages Sidebar တွင် `Page 22`, `Page 23  [၁ 🚫]`, `Page 24  [၂]` ဟု ရှင်းလင်းစွာ ပြသပေးပါသည်။

---

## ၆။ မူရင်း PDF တွင် စာမျက်နှာထပ်နေခြင်း / ကျန်ခဲ့ခြင်း ပြင်ဆင်နည်း

စကင်ဖတ်ထားသော စာအုပ် PDF များတွင် စာမျက်နှာထပ်နေပါက သို့မဟုတ် စာမျက်နှာကျန်ခဲ့ပါက မူရင်း PDF ကို မဖျက်ဘဲ App ထဲတွင် တိုက်ရိုက် ပြင်ဆင်နိုင်ပါသည်။

- **စာမျက်နှာထပ်နေတာ ဖယ်ထားခြင်း (`🗑️ Skip`) သို့မဟုတ် အပြီးဖျက်ခြင်း (`❌ Delete Page`)**:
  - ထပ်နေသော PDF စာမျက်နှာကို ခဏဖယ်ထားလိုပါက Toolbar ရှိ **`🗑️ Skip`** (ပြန်ဖော်နိုင်သည်) ကို နှိပ်ပါ။
  - Project စာရင်းထဲမှ အပြီးတိုင် ဖျက်ထုတ်လိုပါက **`➕ Page ▾ -> ❌ Delete Page`** (သို့မဟုတ် Pages Sidebar တွင် Right-click -> `❌ Delete Page`) ကို နှိပ်နိုင်ပါသည် (မူရင်း PDF ဖိုင်ကို မထိခိုက်ဘဲ Project ထဲမှသာ ဖျက်ပေးမည်ဖြစ်ပြီး နောက်စာမျက်နှာနံပါတ်များ အော်တို ပြန်ညှိပေးပါမည်)။
- **ကျန်ခဲ့သော စာမျက်နှာအသစ် ထပ်ထည့်ခြင်း & ဖုန်းဓာတ်ပုံတွဲခြင်း (`➕ Page ▾`)**:
  - **`➕ Page ▾ -> Insert Missing Page After / Before`** (သို့မဟုတ် Sidebar Right-click) ဖြင့် ကျန်ခဲ့သောနေရာတွင် စာမျက်နှာအသစ် ထပ်ထည့်နိုင်ပါသည်။
  - ကျန်ခဲ့သော စာမျက်နှာကို ဖုန်းဖြင့်ဓာတ်ပုံရိုက်ထားပါက **`➕ Page ▾ -> 🖼️ Attach Photo (.jpg/.png)...`** ဖြင့် ဘယ်ဘက် Viewer တွင် တွဲကြည့်ရင်း (Zoom/Pan အပြည့်အစုံဖြင့်) ညာဘက်တွင် စာရိုက်ထည့်နိုင်ပါသည်။
  - စာမျက်နှာနံပါတ်အစဉ်နှင့် Word (`.docx`) Export တွင် နေရာမှန်အတိုင်း အလိုအလျောက် ပါဝင်သွားပါမည်။

- **တစ်အုပ်လုံး Header / Page-number လိုင်းများ အော်တိုရှင်းခြင်း (`🧹 Clean Headers / Footers`)**:
  - `Page -> 🧹 Clean Headers / Footers...` (သို့မဟုတ် `➕ Page ▾ -> 🧹 Clean Headers / Footers...`) ကို နှိပ်ပါ (Editor ထဲမှာ Header စာသား ဥပမာ `ရူပသိဒ္ဓိဂဏ္ဌိ` ကို Select မှတ်ပြီး ဖွင့်ပါက အလိုအလျောက် ဖြည့်ပေးပါသည်)။
  - စာမျက်နှာအပိုင်းအခြား (ဥပမာ - `Page 24` မှ `816` အထိ) ရွေးပြီး **ထိပ်ဆုံး (၁–၃ လိုင်း) ထဲက Header စာသားနှင့် စာမျက်နှာနံပါတ်သီးသန့်လိုင်းများ** (`၂၀`, `၂၁`, `၂၀ ရူပသိဒ္ဓိဂဏ္ဌိ`) ကို စာကိုယ်အလယ်ထဲက စာသားများ မထိခိုက်ဘဲ **`🔍 Preview`** စစ်ပြီးမှ တစ်ချက်တည်း ရှင်းနိုင်ပါသည်။

---

## ၇။ Microsoft Word (`.docx`) Export ထုတ်ခြင်း

1. Toolbar ပေါ်ရှိ **`📝 Export Word (.docx)`** (`Ctrl+E`) ကို နှိပ်ပါ။
2. Default Font (**`Pyidaungsu 12pt`**) — MS Word တွင် မြန်မာစာ Font မပြောင်းသွားစေရန် Complex Script (`w:cs`, `w:szCs`) များအပါအဝင် တိကျစွာ ထည့်သွင်းပေးထားပါသည်။
3. **Page Break**: PDF စာမျက်နှာတစ်ခုပြီးတိုင်း Word တွင် Page Break အလိုအလျောက် ခြားပေးပါသည်။
4. Editor ထဲတွင် ပြင်ဆင်ထားသော Heading 1/2/3, Bold, Italic, Underline, Alignment, List နှင့် Page Numbering (Header/Footer) များအတိုင်း `.docx` ဖိုင်ထဲသို့ အပြည့်အစုံ ပါဝင်သွားပါမည်။

---

## ၈။ အသုံးများသော Keyboard Shortcuts

| Shortcut | လုပ်ဆောင်ချက် |
|----------|---------------|
| `Ctrl+N` | Import PDF + OCR (Project အသစ်စရန်) |
| `Ctrl+Shift+O` | Projects Manager (လုပ်လက်စ Project များကြည့်ရန်) |
| `Ctrl+O` | Open Project File (`.lexoproof.json`) |
| `Ctrl+S` / `Ctrl+Shift+S` | Save Project / Save Project As... |
| `Ctrl+E` | Export Word (`.docx`) |
| `Alt+Left` / `Alt+Right` | ရှေ့စာမျက်နှာ / နောက်စာမျက်နှာ ကူးရန် |
| `Ctrl+D` | Mark Page Done (`✓`) |
| `Ctrl+B` / `Ctrl+I` / `Ctrl+U` | Bold / Italic / Underline |
| `Ctrl+1` – `Ctrl+9` | မှတ်ထားသော Quick Style Presets ၁ မှ ၉ ကို အမြန်သုံးရန် |
| `Ctrl+H` / `Ctrl+F` | Find & Replace (စာမျက်နှာ / တစ်အုပ်လုံး) |
| `Ctrl++` / `Ctrl+-` | PDF Zoom In / Zoom Out |
