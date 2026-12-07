// Wspólny silnik tablic matrycowych (LED / LCD) zbudowanych z modułów 96×64 px.
// Treść rysuje się w natywnej rozdzielczości (1 piksel = 1 dioda), a potem powiększa:
//   LED – okrągłe diody z poświatą, kolor RGB (wygładzanie), płynne przewijanie,
//   LCD – kwadratowe piksele z siatką, monochromatyczny (próg), przewijanie skokowe.
"use strict";

const MODUL_W = 96, MODUL_H = 64;
// podział modułu 64 px na wiersze: 2 → 32+32, 3 → 21+21+22, 4 → 16×4
const PODZIAL = {2: [0, 32], 3: [0, 21, 42], 4: [0, 16, 32, 48]};

class Ekran {
  constructor(cv, o) {
    this.cv = cv; this.g = cv.getContext("2d");
    this.o = Object.assign({panele: 8, wiersze: 9, naModul: 3, S: "auto", styl: "led", gora: 34, dol: 4, bok: 5, przerwa: 3,
      tlo: "#0d1a46"}, o);
    // wielkość jednej diody/piksela w pikselach monitora – całkowita, żeby przeglądarka nie skalowała
    // obrazu (skalowanie siatki daje mory). „auto” = największa, która mieści się w oknie.
    this.o.naModul = PODZIAL[this.o.naModul] ? this.o.naModul : 3;
    this.o.bloki = Math.max(1, Math.ceil(this.o.wiersze / this.o.naModul));
    if (this.o.S === "auto" || !(this.o.S >= 1)) this.o.S = Ekran.autoS(this.o);
    this.autoS = o.S === "auto" || o.S === undefined;
    const {panele, bloki, S} = this.o;
    this.W = panele * MODUL_W; this.H = bloki * MODUL_H;
    this.fb = new OffscreenCanvas(this.W, this.H);            // bufor 1:1 (dioda = piksel)
    this.fg = this.fb.getContext("2d", {willReadFrequently: this.o.styl === "lcd"});
    this.wiersze = this.o.wiersze;
    this.wysWiersza = MODUL_H / this.o.naModul;
    // wymiary w pikselach ekranu
    this.dx = this.o.bok * S; this.dy = this.o.gora * S;
    this.szer = this.W * S + 2 * this.dx;
    this.wys = this.dy + this.H * S + (bloki - 1) * this.o.przerwa * S + this.o.dol * S;
    cv.width = this.szer; cv.height = this.wys;
    this.warstwa = new OffscreenCanvas(this.W * S, MODUL_H * S);
    this.wg = this.warstwa.getContext("2d");
    this.maska = this._maska();
    addEventListener("resize", () => this.dopasuj()); this.dopasuj();
  }

  static autoS(o) {
    const dpr = devicePixelRatio || 1;
    const szer = o.panele * MODUL_W + 2 * o.bok, wys = o.gora + o.bloki * (MODUL_H + o.przerwa) + o.dol;
    return Math.max(2, Math.min(10, Math.floor(Math.min(innerWidth * dpr / szer, innerHeight * dpr / wys))));
  }

  dopasuj() {
    if (this.autoS && Ekran.autoS(this.o) !== this.o.S) {      // zmiana okna – przelicz od nowa
      clearTimeout(this._t); this._t = setTimeout(() => location.reload(), 400); return;
    }
    const dpr = devicePixelRatio || 1;
    const s = Math.min(1 / dpr, innerWidth / this.szer, innerHeight / this.wys);
    this.cv.style.width = this.szer * s + "px"; this.cv.style.height = this.wys * s + "px";
    this.cv.style.marginTop = Math.max(0, (innerHeight - this.wys * s) / 2) + "px";
  }

  _maska() {           // jeden kafelek S×S: dioda (koło) albo piksel LCD (kwadrat z przerwą)
    const S = this.o.S, c = new OffscreenCanvas(S, S), g = c.getContext("2d");
    // przy małych diodach (mało pikseli monitora) przerwy są półprzezroczyste, żeby obraz nie ściemniał
    const male = S <= 3;
    if (this.o.styl === "led") {
      if (male) { g.fillStyle = "rgba(255,255,255,0.55)"; g.fillRect(0, 0, S, S); }
      g.fillStyle = "#fff"; g.beginPath(); g.arc(S / 2, S / 2, Math.max(S * 0.42, 0.9), 0, Math.PI * 2); g.fill();
    } else {
      const p = Math.max(1, Math.round(S * 0.12));
      g.fillStyle = male ? "rgba(255,255,255,0.7)" : "rgba(255,255,255,0.15)"; g.fillRect(0, 0, S, S);
      g.fillStyle = "#fff"; g.fillRect(0, 0, S - p, S - p);
    }
    return this.wg.createPattern(c, "repeat");
  }

  // położenie wiersza w buforze (moduł 64 px dzielony na 2/3/4 wiersze)
  wiersz(i) {
    const n = this.o.naModul, p = PODZIAL[n];
    const blok = Math.floor(i / n), w = i % n;
    const y0 = blok * MODUL_H + p[w];
    return {y: y0, h: (w + 1 < n ? p[w + 1] : MODUL_H) - p[w]};
  }

  // LCD: próg – każdy piksel albo „zapalony” (kolor tekstu) albo tło
  progLCD(tlo, txt) {
    const im = this.fg.getImageData(0, 0, this.W, this.H), d = im.data;
    const [tr, tg, tb] = tlo, [xr, xg, xb] = txt;
    for (let i = 0; i < d.length; i += 4) {
      const jas = (d[i] * 0.3 + d[i + 1] * 0.59 + d[i + 2] * 0.11);
      const zap = jas > 115;
      d[i] = zap ? xr : tr; d[i + 1] = zap ? xg : tg; d[i + 2] = zap ? xb : tb; d[i + 3] = 255;
    }
    this.fg.putImageData(im, 0, 0);
  }

  // przeniesienie bufora na ekran: blok po bloku, z przerwami między modułami
  pokaz(rysujObudowe) {
    const {S, bloki, przerwa, styl} = this.o, g = this.g;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = this.o.tlo; g.fillRect(0, 0, this.szer, this.wys);
    if (rysujObudowe) rysujObudowe(g, this);
    for (let b = 0; b < bloki; b++) {
      const y = this.dy + b * (MODUL_H + przerwa) * S;
      const wg = this.wg;
      wg.globalCompositeOperation = "source-over";
      wg.fillStyle = "#000"; wg.fillRect(0, 0, this.warstwa.width, this.warstwa.height);
      wg.imageSmoothingEnabled = false;
      wg.drawImage(this.fb, 0, b * MODUL_H, this.W, MODUL_H, 0, 0, this.W * S, MODUL_H * S);
      // wygaszone diody nie znikają całkiem – widać ich siatkę
      wg.globalCompositeOperation = "lighter";
      wg.fillStyle = styl === "led" ? "rgb(18,18,24)" : "rgb(10,14,40)";
      wg.fillRect(0, 0, this.warstwa.width, this.warstwa.height);
      wg.globalCompositeOperation = "destination-in";
      wg.fillStyle = this.maska; wg.fillRect(0, 0, this.warstwa.width, this.warstwa.height);
      wg.globalCompositeOperation = "source-over";
      g.fillStyle = "#020204"; g.fillRect(this.dx, y, this.W * S, MODUL_H * S);
      if (styl === "led") {                      // poświata
        g.save(); g.globalAlpha = 0.33; g.imageSmoothingEnabled = true;
        g.filter = `blur(${S * 0.9}px)`;
        g.drawImage(this.fb, 0, b * MODUL_H, this.W, MODUL_H, this.dx, y, this.W * S, MODUL_H * S);
        g.restore();
      }
      g.drawImage(this.warstwa, this.dx, y);
      // styki modułów 96×64 (widoczne łączenia paneli)
      g.fillStyle = "rgba(0,0,0,0.55)";
      const sz = S <= 3 ? 1 : 2;
      for (let p = 1; p < this.o.panele; p++) g.fillRect(this.dx + p * MODUL_W * S - sz / 2, y, sz, MODUL_H * S);
    }
  }
}

// Tekst przewijany w komórce. Zwraca nic; przesunięcie liczone z czasu (px).
function tekstWKomorce(g, txt, x, y, w, h, font, kolor, przes, o = {}) {
  g.save();
  g.beginPath(); g.rect(x, y, w, h); g.clip();
  g.font = font; g.fillStyle = kolor;
  const roz = o.rozstaw || 0;            // odstęp między znakami [px] (pikselowe czcionki LCD)
  if (roz && "letterSpacing" in g) g.letterSpacing = roz + "px";
  g.textBaseline = o.baza !== undefined ? "alphabetic" : "middle";
  const m = Math.max(0, g.measureText(txt).width - (roz && "letterSpacing" in g ? roz : 0));
  const yy = o.baza !== undefined ? Math.round(y + o.baza) : y + h / 2 + (o.dy || 0);
  if (m <= w || przes === null) {
    let sx = 1;
    if (m > w && o.scisk) sx = Math.max(o.scisk, w / m);
    const al = o.wyr || "left";
    // zawsze rysujemy od lewej, od pełnego piksela – inaczej (np. przy letterSpacing i wyśrodkowaniu)
    // tekst wypada na pół piksela i po progowaniu LCD robi się „pogrubiony”
    let x0 = al === "center" ? x + (w - m * sx) / 2 : al === "right" ? x + w - m * sx : x;
    if (o.baza !== undefined) x0 = Math.round(x0);
    g.translate(x0, yy); g.scale(sx, 1);
    g.textAlign = "left"; g.fillText(txt, 0, 0);
  } else {
    // start od lewej krawędzi, potem w lewo; kolejna kopia jedzie za nią
    const okres = m + (o.odstep || 40), p = przes % okres;
    g.textAlign = "left";
    g.fillText(txt, Math.round(x - p), yy);
    g.fillText(txt, Math.round(x - p + okres), yy);
  }
  g.restore();
}

// zegar analogowy (obudowa tablicy LCD; Ipi-6 dopuszcza zegar na obudowie)
function zegar(g, cx, cy, r) {
  const t = new Date(), s = t.getSeconds(), m = t.getMinutes() + s / 60, h = (t.getHours() % 12) + m / 60;
  g.save(); g.translate(cx, cy);
  g.fillStyle = "#f4f4f4"; g.beginPath(); g.arc(0, 0, r, 0, Math.PI * 2); g.fill();
  g.strokeStyle = "#999"; g.lineWidth = r * 0.04; g.stroke();
  g.fillStyle = "#222";
  for (let i = 0; i < 60; i++) {
    g.save(); g.rotate(i * Math.PI / 30);
    const d = i % 5 ? r * 0.04 : r * 0.13, sz = i % 5 ? r * 0.025 : r * 0.06;
    g.fillRect(-sz / 2, -r * 0.92, sz, d); g.restore();
  }
  const wsk = (kat, dl, gr, kol) => {
    g.save(); g.rotate(kat); g.fillStyle = kol; g.fillRect(-gr / 2, -dl, gr, dl * 1.18); g.restore();
  };
  wsk(h * Math.PI / 6, r * 0.55, r * 0.08, "#111");
  wsk(m * Math.PI / 30, r * 0.82, r * 0.06, "#111");
  wsk(s * Math.PI / 30, r * 0.85, r * 0.02, "#c4161c");
  g.fillStyle = "#c4161c"; g.beginPath(); g.arc(0, 0, r * 0.05, 0, Math.PI * 2); g.fill();
  g.restore();
}
