/* Monitor TV antrian bengkel (tanpa framework, berjalan di browser TV).
 * - Polling data tiap 2 detik.
 * - Panggilan baru diantrikan dan diucapkan berurutan (E10) dengan Web Speech API id-ID.
 */
(function () {
    "use strict";

    var app = document.getElementById("app");
    var token = app.dataset.token;
    var dataUrl = "/antrian/monitor/" + encodeURIComponent(token) + "/data";
    var POLL_MS = 2000;

    var lastLogId = 0;
    var initialized = false;
    var soundEnabled = false;
    var speaking = false;
    var speechQueue = [];
    var audioCtx = null;
    var voice = null;

    var $ = function (id) { return document.getElementById(id); };

    // ---------------------------------------------------------------- jam
    var DAYS = ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];
    var MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
        "Agustus", "September", "Oktober", "November", "Desember"];
    function pad(n) { return n < 10 ? "0" + n : "" + n; }
    function tickClock() {
        var d = new Date();
        $("clock-time").textContent = pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
        $("clock-date").textContent = DAYS[d.getDay()] + ", " + d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear();
    }
    setInterval(tickClock, 1000);
    tickClock();

    // ---------------------------------------------------------------- suara
    function pickVoice() {
        if (!("speechSynthesis" in window)) { return; }
        var voices = window.speechSynthesis.getVoices();
        voice = voices.find(function (v) { return /^id([-_]|$)/i.test(v.lang); }) || null;
    }
    if ("speechSynthesis" in window) {
        pickVoice();
        window.speechSynthesis.onvoiceschanged = pickVoice;
    }

    function chime() {
        return new Promise(function (resolve) {
            if (!audioCtx) { resolve(); return; }
            var notes = [659.25, 523.25, 392.0]; // ding-dong
            var t = audioCtx.currentTime;
            notes.forEach(function (freq, i) {
                var osc = audioCtx.createOscillator();
                var gain = audioCtx.createGain();
                osc.type = "sine";
                osc.frequency.value = freq;
                gain.gain.setValueAtTime(0.0001, t + i * 0.45);
                gain.gain.exponentialRampToValueAtTime(0.4, t + i * 0.45 + 0.02);
                gain.gain.exponentialRampToValueAtTime(0.0001, t + i * 0.45 + 0.8);
                osc.connect(gain).connect(audioCtx.destination);
                osc.start(t + i * 0.45);
                osc.stop(t + i * 0.45 + 0.85);
            });
            setTimeout(resolve, notes.length * 450 + 500);
        });
    }

    function speak(text) {
        return new Promise(function (resolve) {
            if (!("speechSynthesis" in window)) { resolve(); return; }
            var u = new SpeechSynthesisUtterance(text);
            u.lang = "id-ID";
            if (voice) { u.voice = voice; }
            u.rate = 0.9;
            var done = false;
            var finish = function () { if (!done) { done = true; resolve(); } };
            u.onend = finish;
            u.onerror = finish;
            // Pengaman jika event onend tidak terpanggil di beberapa browser TV.
            setTimeout(finish, 15000);
            window.speechSynthesis.speak(u);
        });
    }

    function showHero(item) {
        var hero = $("hero");
        $("hero-number").textContent = item.number || "-";
        $("hero-dest").textContent = item.destination ? "→ " + capitalize(item.destination) : "";
        $("hero-label").textContent = item.kind === "cashier" ? "Ke Kasir" : "Nomor Dipanggil";
        hero.classList.toggle("is-cashier", item.kind === "cashier");
        hero.classList.remove("flash");
        void hero.offsetWidth; // restart animasi
        hero.classList.add("flash");
    }

    function capitalize(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }

    async function processQueue() {
        if (speaking) { return; }
        speaking = true;
        while (speechQueue.length) {
            var item = speechQueue.shift();
            showHero(item);
            if (soundEnabled) {
                await chime();
                await speak(item.text);
                await new Promise(function (r) { setTimeout(r, 600); });
                await speak(item.text); // diulang dua kali agar jelas
                await new Promise(function (r) { setTimeout(r, 800); });
            } else {
                await new Promise(function (r) { setTimeout(r, 3000); });
            }
        }
        speaking = false;
    }

    function enableSound() {
        soundEnabled = true;
        try {
            var Ctx = window.AudioContext || window.webkitAudioContext;
            if (Ctx && !audioCtx) { audioCtx = new Ctx(); }
            if (audioCtx && audioCtx.state === "suspended") { audioCtx.resume(); }
        } catch (e) { /* tanpa chime */ }
        if ("speechSynthesis" in window) {
            // "Membuka kunci" speech synthesis dengan ucapan kosong.
            var u = new SpeechSynthesisUtterance(" ");
            u.lang = "id-ID";
            window.speechSynthesis.speak(u);
        }
        $("sound-overlay").classList.add("hidden");
    }
    $("sound-overlay").addEventListener("click", enableSound);
    document.addEventListener("keydown", function (ev) {
        if (!soundEnabled && (ev.key === "Enter" || ev.key === " ")) { enableSound(); }
    });

    // ---------------------------------------------------------------- render
    function el(tag, cls, text) {
        var e = document.createElement(tag);
        if (cls) { e.className = cls; }
        if (text !== undefined) { e.textContent = text; }
        return e;
    }

    function renderCalled(container, items) {
        container.replaceChildren();
        if (!items.length) { container.appendChild(el("div", "empty", "-")); return; }
        items.forEach(function (it) {
            var row = el("div", "called-item");
            row.appendChild(el("span", "num", it.number));
            row.appendChild(el("span", "meja", it.meja));
            container.appendChild(row);
        });
    }

    function renderChips(container, numbers, emptyText) {
        container.replaceChildren();
        if (!numbers.length) { container.appendChild(el("div", "empty", emptyText)); return; }
        numbers.forEach(function (n) { container.appendChild(el("span", "chip", n)); });
    }

    function render(data) {
        renderCalled($("booking-called"), data.booking.called);
        renderCalled($("nonbooking-called"), data.non_booking.called);
        renderChips($("booking-waiting"), data.booking.waiting, "Tidak ada antrian");
        renderChips($("nonbooking-waiting"), data.non_booking.waiting, "Tidak ada antrian");
        renderChips($("cashier"), data.cashier, "-");
        $("booking-count").textContent = data.booking.waiting.length;
        $("nonbooking-count").textContent = data.non_booking.waiting.length;
        if (!initialized && data.latest) { showHero(data.latest); $("hero").classList.remove("flash"); }
    }

    async function poll() {
        try {
            var url = initialized ? dataUrl + "?after=" + lastLogId : dataUrl;
            var res = await fetch(url, { cache: "no-store" });
            if (!res.ok) { throw new Error("HTTP " + res.status); }
            var data = await res.json();
            render(data);
            if (initialized) {
                (data.announcements || []).forEach(function (a) { speechQueue.push(a); });
                processQueue();
            }
            lastLogId = Math.max(lastLogId, data.last_log_id || 0);
            initialized = true;
            $("status").textContent = "Terhubung";
            $("status").classList.remove("offline");
        } catch (e) {
            $("status").textContent = "Koneksi terputus, mencoba lagi...";
            $("status").classList.add("offline");
        } finally {
            setTimeout(poll, POLL_MS);
        }
    }
    poll();
})();
