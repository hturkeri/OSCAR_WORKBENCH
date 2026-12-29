// opencode v2 eklentisi: her araç çağrısından önce ve sonra kancalar/kanca.py'yi çalıştırır.
// Karar "engelle" ise çağrı bir hata ile durdurulur ve mesaj modele döner (model girdisini düzeltip yeniden dener).
// Ayarlar (python yolu, kanca yolu, günlük yolu) kur.py'nin yazdığı ayar.json'dadır.
import { spawnSync } from "node:child_process"
import { readFileSync } from "node:fs"

const AYAR = JSON.parse(readFileSync(new URL("./ayar.json", import.meta.url), "utf-8"))

function kanca(olay) {
  const r = spawnSync(AYAR.python, ["-I", AYAR.kanca], {
    input: JSON.stringify({ ...olay, gunluk: AYAR.gunluk }),
    encoding: "utf-8",
    timeout: 15000,
  })
  try {
    return JSON.parse(r.stdout || "{}")
  } catch {
    return { karar: "izin", mesaj: "kanca çıktısı okunamadı" }
  }
}

const tanim = {
  id: "yanma.kanca",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", (event) => {
      const k = kanca({ olay: "once", arac: event.tool, girdi: event.input })
      if (k.karar === "engelle") throw new Error(k.mesaj)
    })
    await ctx.tool.hook("execute.after", (event) => {
      const sonuc = event.status === "error" ? { hata: event.error?.message } : event.result
      kanca({ olay: "sonra", arac: event.tool, girdi: event.input, sonuc })
    })
  },
}

// Plugin.define paketi kuruluysa onu kullan; değilse düz tanımı dışa aktar.
const paket = await import("@opencode/plugin").catch(() => null)
export default paket?.Plugin?.define ? paket.Plugin.define(tanim) : tanim
