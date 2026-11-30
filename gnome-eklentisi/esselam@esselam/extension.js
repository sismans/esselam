// Esselam Pencere Yardımcısı — Esselam'ın pencereleri öne getirebilmesi için küçük D-Bus arayüzü.
// Wayland'de uygulamalar başka uygulamaların pencerelerini etkinleştiremez; bunu yalnızca
// GNOME Shell yapabilir. Bu eklenti o işi Esselam adına yapar.
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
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

class Hizmet {
    constructor() {
        this._gizlenenler = [];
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
        const w = global.display.get_focus_window();
        if (!w)
            return false;
        if (islem === 'kucult') {
            w.minimize();
        } else if (islem === 'buyut') {
            try { w.maximize(Meta.MaximizeFlags.BOTH); } catch (e) { w.maximize(); }
        } else if (islem === 'eski') {
            try { w.unmaximize(Meta.MaximizeFlags.BOTH); } catch (e) { w.unmaximize(); }
        } else if (islem === 'tamekran') {
            w.is_fullscreen() ? w.unmake_fullscreen() : w.make_fullscreen();
        } else {
            return false;
        }
        return true;
    }
}

export default class EsselamPencere extends Extension {
    enable() {
        this._nesne = Gio.DBusExportedObject.wrapJSObject(ARAYUZ, new Hizmet());
        this._nesne.export(Gio.DBus.session, '/org/esselam/Pencere');
        this._ad = Gio.bus_own_name(Gio.BusType.SESSION, 'org.esselam.Pencere',
            Gio.BusNameOwnerFlags.NONE, null, null, null);
    }

    disable() {
        this._nesne?.unexport();
        this._nesne = null;
        if (this._ad) {
            Gio.bus_unown_name(this._ad);
            this._ad = 0;
        }
    }
}
