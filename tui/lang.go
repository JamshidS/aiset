package main

import (
	"fmt"
	"os"
	"path/filepath"
	"sync/atomic"
)

// The interface is written in English; T looks a text up in the Turkish table while Turkish is on.
// The flag is atomic because the scanner words an agent's status in its own goroutine.
var turkish atomic.Bool

func T(s string) string {
	if turkish.Load() {
		if v, ok := tr[s]; ok {
			return v
		}
	}
	return s
}

func langFile(home string) string { return filepath.Join(aisetHome(home), "floor-lang") }

func loadLang(home string) { turkish.Store(text(langFile(home)) == "tr") }

// toggleLang switches the language and remembers it. If it can't be saved, it still applies to this run.
func toggleLang(home string) {
	on := !turkish.Load()
	turkish.Store(on)
	lang := "en"
	if on {
		lang = "tr"
	}
	_ = os.MkdirAll(filepath.Dir(langFile(home)), 0o755)
	_ = os.WriteFile(langFile(home), []byte(lang+"\n"), 0o644)
}

func pct(v float64) string {
	if turkish.Load() {
		return fmt.Sprintf("%%%.0f", v)
	}
	return fmt.Sprintf("%.0f%%", v)
}

func helpText() []string {
	out := make([]string, len(helpLines))
	for i, l := range helpLines {
		out[i] = T(l)
	}
	return out
}

var tr = map[string]string{
	"Nobody is at a desk right now.":     "Şu an masada kimse yok.",
	"a: change the view":                 "a: görünümü değiştir",
	" · ↓ more":                          " · ↓ devamı var",
	"WORKSPACE":                          "ÇALIŞMA ALANI",
	"⇣ %d received":                      "⇣ %d aldı",
	"⇡ %d sent":                          "⇡ %d verdi",
	"no process · no memory":             "süreç yok · bellek boş",
	"desk empty · work done":             "masa boş · iş bitti",
	"PID %d shared process":              "PID %d ortak süreç",
	"No hand-overs between agents yet.":  "Ajanlar arasında henüz aktarım yok.",
	"DATA EXCHANGE":                      "VERİ ALIŞVERİŞİ",
	"task · message · report · file  %d": "görev · mesaj · rapor · dosya  %d",
	"HARDWARE":                           "DONANIM",
	"measuring…":                         "ölçülüyor…",
	"PROCESSOR":                          "İŞLEMCİ",
	"MEMORY":                             "BELLEK",
	"agents ":                            "ajanlar ",
	" cache ":                            " önbellek ",
	"GRAPHICS":                           "EKRAN KARTI",
	" · asleep (saving power)":           " · uykuda (güç tasarrufu)",
	"no readable graphics card":          "okunabilen ekran kartı yok",
	"NETWORK · DISK":                     "AĞ · DİSK",
	" read ":                             " oku ",
	" write ":                            " yaz ",
	"BUSIEST PROCESSES":                  "EN MEŞGUL SÜREÇLER",
	"load ":                              "yük ",
	" working, waiting for the result":   " çalışıyor, sonucu bekliyor",
	"session closed":                     "oturum kapalı",
	"silent · last step: ":               "sessiz · son iş: ",
	"waiting for your approval: ":        "onayını bekliyor: ",
	"thinking":                           "düşünüyor",
	"new session":                        "yeni oturum",
	"report delivered":                   "rapor teslim edildi",
	"waiting for you":                    "seni bekliyor",
	"ready for instructions":             "yeni talimat bekliyor",
	"Terminal too small: at least 70×18 is needed.": "Terminal çok küçük: en az 70×18 gerekli.",
	"LINK":                                 "BAĞLANTI",
	" scanning for agent signals…":         " ajan sinyalleri taranıyor…",
	"HELP":                                 "YARDIM",
	"press any key to close":               "kapatmak için bir tuşa bas",
	"◆ %d WAITING FOR YOU":                 "◆ %d SENİ BEKLİYOR",
	"0 waiting for you":                    "0 seni bekliyor",
	"● %d active":                          "● %d aktif",
	"❯ commands running: %d":               "❯ %d komut çalışıyor",
	"  30 min ":                            "  30 dk ",
	"No agents in this view.":              "Bu görünümde ajan yok.",
	"AGENTS":                               "AJANLAR",
	"DETAILS":                              "AYRINTI",
	"This agent hasn't run a command yet.": "Bu ajan henüz komut çalıştırmadı.",
	"STATUS":                               "DURUM",
	"FROM":                                 "VEREN",
	"WHERE":                                "KONUM",
	"LOAD":                                 "YÜK",
	"%s tokens · context %s · %d steps · ≈ $%.2f": "%s token · bağlam %s · %d işlem · ≈ $%.2f",
	" tokens":                             " token",
	"NOW":                                 "ŞU AN",
	"  … %d more lines (open with Enter)": "  … %d satır daha (Enter ile aç)",
	"SYSTEM PROCESSES":                    "SİSTEM SÜREÇLERİ",
	"  … %d more processes":               "  … %d süreç daha",
	"STREAM":                              "AKIŞ",
	"cut short":                           "yarıda kaldı",
	"background":                          "arka plan",
	"LATEST INSTRUCTION":                  "SON TALİMAT",
	"ASSIGNED TASK · ":                    "VERİLEN GÖREV · ",
	"WORK HANDED OUT":                     "DAĞITTIĞI İŞLER",
	"LATEST MESSAGE":                      "SON MESAJ",
	"REPORT":                              "RAPOR",
	"GLOBAL STREAM":                       "KÜRESEL AKIŞ",
	"all agents":                          "tüm ajanlar",
	"INPUT":                               "GİRDİ",
	"OUTPUT":                              "ÇIKTI",
	"ERROR":                               "HATA",
	"MESSAGE":                             "MESAJ",
	"No result yet; output appears when the command ends.": "Sonuç henüz yok; çıktı komut bitince görünür.",
	"(empty)":                                "(boş)",
	"No files touched with Read/Edit/Write.": "Read/Edit/Write ile dokunulan dosya yok.",
	" SEARCH ❯ ":                             " ARA ❯ ",
	"CLOSED":                                 "KAPALI",
	"DONE":                                   "BİTTİ",
	"READY":                                  "HAZIR",
	"SILENT":                                 "SESSİZ",
	"THINKING":                               "DÜŞÜNÜYOR",
	"WORKING":                                "ÇALIŞIYOR",
	"AWAITING TEAM":                          "EKİBİ BEKLİYOR",
	"NEEDS YOU":                              "SENİ BEKLİYOR",
	"LIVE":                                   "CANLI",
	"COMMANDS":                               "KOMUTLAR",
	"TASK":                                   "GÖREV",
	"FILES":                                  "DOSYALAR",
	"OPEN SESSIONS":                          "AÇIK OTURUMLAR",
	"ACTIVE ONLY":                            "SADECE AKTİF",
	"ALL":                                    "TÜMÜ",
	"FILE":                                   "DOSYA",
	"select":                                 "seç",
	"details":                                "ayrıntı",
	"open":                                   "aç",
	"tab":                                    "sekme",
	"view":                                   "görünüm",
	"workspace":                              "çalışma alanı",
	"search":                                 "ara",
	"follow":                                 "takip",
	"help":                                   "yardım",
	"quit":                                   "çık",
	"select desk":                            "masa seç",
	"open agent":                             "ajanı aç",
	"data exchange":                          "veri alışverişi",
	"back to list":                           "listeye dön",
	"select hand-over":                       "aktarım seç",
	"open content":                           "içeriği aç",
	"desks":                                  "masalar",
	"scroll":                                 "kaydır",
	"back":                                   "geri",
	"↑ ↓ / j k      select an agent or a row":                                                  "↑ ↓ / j k      ajan veya satır seç",
	"→ / Enter      go to the details; Enter again opens the full command and its output":      "→ / Enter      ayrıntı paneline geç; tekrar Enter komutun tamamını ve çıktısını açar",
	"← / Esc        go back":                                                                   "← / Esc        geri dön",
	"1 2 3 4 / Tab  LIVE · COMMANDS · TASK · FILES":                                            "1 2 3 4 / Tab  CANLI · KOMUTLAR · GÖREV · DOSYALAR",
	"o              WORKSPACE: desks, data exchange, memory and hardware (Tab: exchange list)": "o              ÇALIŞMA ALANI: masalar, veri alışverişi, bellek ve donanım (Tab: alışveriş listesi)",
	"a              open sessions → active only → all":                                         "a              açık oturumlar → sadece aktif → tümü",
	"/              search the agents (Esc clears)":                                            "/              ajanlarda ara (Esc temizler)",
	"f              jump to the newest step and follow":                                        "f              en yeni işleme dön ve takip et",
	"PgUp PgDn g G  scroll fast":                                                               "PgUp PgDn g G  hızlı kaydır",
	"q              quit":                                                                      "q              çıkış",
	"Tokens and cost are estimates based on aiset's price table.":                              "Token ve ücret, aiset'in fiyat tablosuyla hesaplanan yaklaşık değerlerdir.",
	"reading %s":             "%s okuyor",
	"writing %s":             "%s yazıyor",
	"editing %s":             "%s düzenliyor",
	"searching: %s":          "arıyor: %s",
	"assigned → %s":          "görev verdi → %s",
	"message → %s":           "mesaj → %s",
	"asking you: %s":         "sana soruyor: %s",
	"delivered the report%s": "raporu teslim etti%s",
	"%s · desks: %d":         "%s · %d masa",
	"hide":                   "gizle",
	"x / X          hide the selected session or hand-over (logs are kept) / show everything again": "x / X          seçili oturumu veya aktarımı gizle (kayıtlar silinmez) / hepsini tekrar göster",
	"Türkçe": "English",
}
