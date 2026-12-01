// Esselam Pencere Yardımcısı — Esselam'ın pencereleri öne getirebilmesi için küçük D-Bus arayüzü.
// Wayland'de uygulamalar başka uygulamaların pencerelerini etkinleştiremez; bunu yalnızca
// GNOME Shell yapabilir. Bu eklenti o işi Esselam adına yapar.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const ARAYUZ = `
<node>
  <interface name="org.esselam.Pencere">
    <method name="Pencereler"><arg type="s" direction="out" name="json"/></method>
    <method name="OneGetir"><arg type="s" direction="in" name="aranan"/><arg type="s" direction="out" name="bulunan"/></method>
    <method name="UygulamaOneGetir"><arg type="s" direction="in" name="kimlik"/><arg type="b" direction="out" name="tamam"/></method>
    <method name="EtkinPencere"><arg type="s" direction="in" name="islem"/><arg type="b" direction="out" name="tamam"/></method>
    <method name="Kapat"><arg type="s" direction="in" name="aranan"/><arg type="i" direction="out" name="sayi"/></method>
    <method name="HepsiniKapat"><arg type="i" direction="out" name="sayi"/></method>
    <method name="Tus"><arg type="s" direction="in" name="tuslar"/><arg type="s" direction="in" name="uygulama"/><arg type="b" direction="out" name="tamam"/></method>
    <method name="Yaz"><arg type="s" direction="in" name="metin"/><arg type="b" direction="out" name="tamam"/></method>
    <method name="Secili"><arg type="s" direction="out" name="metin"/></method>
    <method name="Pano"><arg type="s" direction="out" name="metin"/></method>
    <method name="MasaustunuGoster"><arg type="b" direction="out" name="gizlendi"/></method>
  </interface>
</node>`;

function pencereler() {
    const izleyici = Shell.WindowTracker.get_default();
    return global.get_window_actors()
        .map(a => a.meta_window)
        .filter(w => w && !w.skip_taskbar && w.get_window_type() === Meta.WindowType.NORMAL)
        .map(w => {
            const uyg = izleyici.get_window_app(w);
            return {
                pencere: w,
                baslik: w.get_title() ?? '',
                uygulama: uyg ? uyg.get_name() : '',
                kimlik: uyg ? uyg.get_id() : '',
                sinif: w.get_wm_class() ?? '',
            };
        });
}

function kucult(s) {
    return (s ?? '').toLocaleLowerCase('tr-TR');
}

function esselamMi(w) {
    return kucult(w.get_wm_class()).includes('esselam') || kucult(w.get_title()) === 'esselam';
}

// alt+tab sırası (en son kullanılan önce), Esselam'ın kendi penceresi hariç
function siradakiler() {
    const calisma = global.workspace_manager.get_active_workspace();
    return global.display.get_tab_list(Meta.TabList.NORMAL, calisma).filter(w => !esselamMi(w));
}

// kullanıcının üzerinde çalıştığı pencere: odaktaki (Esselam değilse) ya da en son kullanılan
function hedefPencere() {
    const w = global.display.get_focus_window();
    if (w && !esselamMi(w) && w.get_window_type() === Meta.WindowType.NORMAL)
        return w;
    return siradakiler()[0] ?? null;
}

function tusKodu(ad) {
    const ozel = {ctrl: 'Control_L', shift: 'Shift_L', alt: 'Alt_L', super: 'Super_L'};
    return Clutter[`KEY_${ozel[ad] ?? ad}`];
}

class Hizmet {
    constructor() {
        this._gizlenenler = [];
        // sanal klavye baştan hazır olsun (ilk anda oluşturulunca ilk tuş kaybolabiliyor)
        const koltuk = Clutter.get_default_backend().get_default_seat();
        this._klavye = koltuk.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
    }

    MasaustunuGoster() {
        // açık pencere varsa hepsini simge durumuna küçült; yoksa az önce küçültülenleri geri getir
        const calisma = global.workspace_manager.get_active_workspace();
        const acik = pencereler().map(p => p.pencere)
            .filter(w => !w.minimized && w.get_workspace() === calisma);
        if (acik.length) {
            acik.forEach(w => w.minimize());
            this._gizlenenler = acik;
            return true;
        }
        this._gizlenenler.forEach(w => { try { w.unminimize(); } catch (e) {} });
        this._gizlenenler = [];
        return false;
    }

    Pencereler() {
        return JSON.stringify(pencereler().map(({baslik, uygulama, kimlik, sinif}) =>
            ({baslik, uygulama, kimlik, sinif})));
    }

    HepsiniKapat() {
        // bütün çalışma alanlarındaki normal pencereler (Esselam hariç); kaydedilmemiş iş varsa uygulama sorar
        const liste = pencereler().map(p => p.pencere).filter(w => !esselamMi(w));
        liste.forEach(w => w.delete(global.get_current_time()));
        return liste.length;
    }

    _hedefeGec(uygulama, sonra) {
        // hedef pencereyi öne al, odak oturunca sonra() çalışsın
        let w = hedefPencere();
        if (uygulama) {
            const a = kucult(uygulama);
            const izleyici = Shell.WindowTracker.get_default();
            w = siradakiler().find(x => {
                const u = izleyici.get_window_app(x);
                return kucult(x.get_wm_class()).includes(a) || (u && (kucult(u.get_id()).includes(a) ||
                                                                      kucult(u.get_name()).includes(a)));
            }) ?? null;
        }
        if (!w)
            return false;
        const odakta = global.display.get_focus_window() === w;
        if (!odakta)
            Main.activateWindow(w);
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, odakta ? 30 : 250, () => {
            if (this._klavye)
                sonra();
            return GLib.SOURCE_REMOVE;
        });
        return true;
    }

    _bas(kodlar) {
        // kısayol: hepsine bas, ters sırayla bırak
        let an = GLib.get_monotonic_time();
        kodlar.forEach(k => this._klavye.notify_keyval(an++, k, Clutter.KeyState.PRESSED));
        [...kodlar].reverse().forEach(k => this._klavye.notify_keyval(an++, k, Clutter.KeyState.RELEASED));
    }

    Tus(tuslar, uygulama) {
        // "ctrl+Tab" gibi bir kısayolu ilgili pencereye gönderir (Wayland'de bunu yalnızca GNOME yapabilir)
        const kodlar = tuslar.split('+').map(tusKodu);
        if (kodlar.some(k => k === undefined))
            return false;
        return this._hedefeGec(uygulama, () => this._bas(kodlar));
    }

    Yaz(metin) {
        // dikte: söyleneni önümdeki pencereye harf harf yazar (büyük harf ve Türkçe harfler dahil)
        const kodlar = [...metin].map(h => h === '\n' ? Clutter.KEY_Return : Clutter.unicode_to_keysym(h.codePointAt(0)));
        return this._hedefeGec('', () => kodlar.forEach(k => this._bas([k])));
    }

    PanoAsync(_param, cagri) {
        St.Clipboard.get_default().get_text(St.ClipboardType.CLIPBOARD,
            (_p, metin) => cagri.return_value(new GLib.Variant('(s)', [metin ?? ''])));
    }

    SeciliAsync(_param, cagri) {
        // önümdeki pencerede seçili yazıyı kopyala ve getir; seçili bir şey yoksa panoyu eski haline koy
        const pano = St.Clipboard.get_default();
        const tur = St.ClipboardType.CLIPBOARD;
        pano.get_text(tur, (_p, eski) => {
            pano.set_text(tur, '');
            const tamam = this._hedefeGec('', () => {
                this._bas([Clutter.KEY_Control_L, Clutter.KEY_c]);
                GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
                    pano.get_text(tur, (_q, yeni) => {
                        if (!yeni && eski)
                            pano.set_text(tur, eski);
                        cagri.return_value(new GLib.Variant('(s)', [yeni ?? '']));
                    });
                    return GLib.SOURCE_REMOVE;
                });
            });
            if (!tamam) {
                if (eski)
                    pano.set_text(tur, eski);
                cagri.return_value(new GLib.Variant('(s)', ['']));
            }
        });
    }

    Kapat(aranan) {
        // uygulama kimliği/adı tutan bütün pencereleri nazikçe kapat (kaydet mi diye sorabilirler)
        const a = kucult(aranan);
        const liste = pencereler().filter(p => kucult(p.kimlik).replace(/\.desktop$/, '') === a ||
                                               kucult(p.uygulama) === a || kucult(p.sinif) === a);
        liste.forEach(p => p.pencere.delete(global.get_current_time()));
        return liste.length;
    }

    OneGetir(aranan) {
        // önce uygulama adında / kimliğinde, sonra pencere başlığında ara; en son kullanılan önce
        const a = kucult(aranan);
        const liste = pencereler().sort((x, y) => y.pencere.get_user_time() - x.pencere.get_user_time());
        const bul = liste.find(p => kucult(p.uygulama).includes(a) || kucult(p.kimlik).includes(a) ||
                                    kucult(p.sinif).includes(a)) ??
                    liste.find(p => kucult(p.baslik).includes(a));
        if (!bul)
            return '';
        Main.activateWindow(bul.pencere);
        return bul.baslik || bul.uygulama;
    }

    UygulamaOneGetir(kimlik) {
        const uyg = Shell.AppSystem.get_default().lookup_app(kimlik);
        if (!uyg)
            return false;
        uyg.activate();
        return true;
    }

    EtkinPencere(islem) {
        if (islem === 'genelbakis') {
            Main.overview.toggle();
            return true;
        }
        if (islem === 'uygulamalar') {
            Main.overview.showApps();
            return true;
        }
        if (islem === 'sonraki' || islem === 'onceki') {
            // alt+tab gibi: bir öncekine geç; "önceki" ise sıranın en sonundakine
            const liste = siradakiler();
            if (liste.length < 2)
                return false;
            Main.activateWindow(islem === 'sonraki' ? liste[1] : liste[liste.length - 1]);
            return true;
        }
        const w = hedefPencere();
        if (!w)
            return false;
        if (islem === 'kapat') {
            w.delete(global.get_current_time());
        } else if (islem === 'kucult') {
            w.minimize();
        } else if (islem === 'buyut') {
            try { w.maximize(Meta.MaximizeFlags.BOTH); } catch (e) { w.maximize(); }
        } else if (islem === 'eski') {
            try { w.unmaximize(Meta.MaximizeFlags.BOTH); } catch (e) { w.unmaximize(); }
        } else if (islem === 'tamekran') {
            w.is_fullscreen() ? w.unmake_fullscreen() : w.make_fullscreen();
        } else if (islem === 'sola' || islem === 'saga' || islem === 'ortala') {
            if (w.is_fullscreen())
                w.unmake_fullscreen();
            try { w.unmaximize(Meta.MaximizeFlags.BOTH); } catch (e) { w.unmaximize(); }
            const alan = w.get_work_area_current_monitor();
            const yarim = Math.floor(alan.width / 2);
            if (islem === 'ortala') {
                const c = w.get_frame_rect();
                const g = Math.min(c.width, alan.width), y = Math.min(c.height, alan.height);
                w.move_resize_frame(true, alan.x + Math.floor((alan.width - g) / 2),
                    alan.y + Math.floor((alan.height - y) / 2), g, y);
            } else {
                w.move_resize_frame(true, islem === 'sola' ? alan.x : alan.x + yarim, alan.y, yarim, alan.height);
            }
            Main.activateWindow(w);
        } else {
            return false;
        }
        return true;
    }
}

export default class EsselamPencere extends Extension {
    enable() {
        this._hizmet = new Hizmet();
        this._nesne = Gio.DBusExportedObject.wrapJSObject(ARAYUZ, this._hizmet);
        this._nesne.export(Gio.DBus.session, '/org/esselam/Pencere');
        this._ad = Gio.bus_own_name(Gio.BusType.SESSION, 'org.esselam.Pencere',
            Gio.BusNameOwnerFlags.NONE, null, null, null);
    }

    disable() {
        this._nesne?.unexport();
        this._nesne = null;
        if (this._hizmet) {
            this._hizmet._klavye = null;     // sanal klavyeyi bırak
            this._hizmet = null;
        }
        if (this._ad) {
            Gio.bus_unown_name(this._ad);
            this._ad = 0;
        }
    }
}
