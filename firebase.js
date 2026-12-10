// Prijava preko Googlea i spremanje omiljenih u Firestore (users/<uid>).
// Bez postavki u firebase-config.js ne radi ništa.
const cfg = window.FIREBASE_CONFIG;
if (cfg && cfg.apiKey) {
  const V = "13.3.0";
  const [{ initializeApp }, A, F] = await Promise.all([
    import(`https://www.gstatic.com/firebasejs/${V}/firebase-app.js`),
    import(`https://www.gstatic.com/firebasejs/${V}/firebase-auth.js`),
    import(`https://www.gstatic.com/firebasejs/${V}/firebase-firestore.js`),
  ]);
  const app = initializeApp(cfg);
  const auth = A.getAuth(app);
  const db = F.getFirestore(app);
  const btn = document.getElementById("login");
  const toast = (m) => { const t = document.getElementById("toast"); t.textContent = m; t.classList.add("on"); setTimeout(() => t.classList.remove("on"), 4200); };
  let ref = null, stop = null, zadnje = "";

  const oblak = {
    korisnik: null,
    async prijava() {
      try { await A.signInWithPopup(auth, new A.GoogleAuthProvider()); }
      catch (e) {
        if (e?.code === "auth/popup-blocked" || e?.code === "auth/operation-not-supported-in-this-environment") {
          try { await A.signInWithRedirect(auth, new A.GoogleAuthProvider()); return; } catch (e2) {}
        }
        if (e?.code !== "auth/popup-closed-by-user" && e?.code !== "auth/cancelled-popup-request") toast("Prijava nije uspjela. Pokušaj ponovno.");
      }
    },
    async spremi(list) {
      if (!ref) return;
      const s = JSON.stringify(list);
      if (s === zadnje) return;
      zadnje = s;
      try { await F.setDoc(ref, { spremljeno: list, azurirano: F.serverTimestamp() }); }
      catch (e) { toast("Spremanje na račun nije uspjelo. Recept je spremljen na ovom uređaju."); }
    },
  };
  // Zbirni broj spremanja po receptu (bez imena) i preporuke urednice.
  const srcaRef = F.doc(db, "brojaci", "srca");
  const izborRef = F.doc(db, "urednik", "izbor");
  oblak.brojac = async (id, d) => {
    if (!ref) return; // broje se samo prijavljeni
    try { await F.setDoc(srcaRef, { n: { [id]: F.increment(d) } }, { merge: true }); } catch (e) {}
  };
  oblak.preporuci = async (url, on) => {
    try { await F.setDoc(izborRef, { urls: on ? F.arrayUnion(url) : F.arrayRemove(url) }, { merge: true }); }
    catch (e) { toast("Preporuka se nije spremila."); }
  };
  F.onSnapshot(srcaRef, (s) => window.postaviBrojace?.(s.exists() ? s.data().n || {} : {}), () => {});
  F.onSnapshot(izborRef, (s) => window.postaviBrojace?.(null, s.exists() ? s.data().urls || [] : []), () => {});
  // Prijedlozi posjetitelja: svatko prijavljen može poslati link, samo urednica ih vidi i odobrava.
  const prijRef = F.collection(db, "prijedlozi");
  let stopPrij = null;
  oblak.predlozi = async (url, napomena) => {
    if (!ref) { toast("Za prijedlog se prvo prijavi."); return false; }
    const d = { url, kad: F.serverTimestamp(), stanje: "novo" };
    if (napomena) d.napomena = napomena.slice(0, 300);
    try { await F.addDoc(prijRef, d); return true; }
    catch (e) { toast("Prijedlog se nije poslao. Pokušaj ponovno."); return false; }
  };
  oblak.odluci = async (id, stanje) => {
    try { await F.updateDoc(F.doc(db, "prijedlozi", id), { stanje }); }
    catch (e) { toast("Promjena se nije spremila."); }
  };
  const pratiPrijedloge = (da) => {
    stopPrij?.(); stopPrij = null;
    if (!da) { window.postaviPrijedloge?.([]); return; }
    stopPrij = F.onSnapshot(F.query(prijRef, F.orderBy("kad", "desc"), F.limit(200)), (snap) => {
      window.postaviPrijedloge?.(snap.docs.map((d) => {
        const x = d.data();
        return { id: d.id, url: x.url, napomena: x.napomena || "", stanje: x.stanje, kad: x.kad?.toDate?.().toISOString() || "" };
      }));
    }, () => toast("Prijedlozi se trenutno ne mogu učitati."));
  };
  window.oblak = oblak;
  btn.classList.remove("hide");
  document.getElementById("predlozi")?.classList.remove("hide");
  btn.addEventListener("click", async () => {
    if (oblak.korisnik) { await A.signOut(auth); toast("Odjavljena si. Spremljeni ostaju i na ovom uređaju."); }
    else oblak.prijava();
  });

  A.onAuthStateChanged(auth, async (u) => {
    stop?.(); stop = null; ref = null; zadnje = "";
    oblak.korisnik = u ? (u.displayName?.split(" ")[0] || u.email || "ti") : null;
    btn.textContent = u ? `Odjava (${oblak.korisnik})` : "Prijava";
    window.osvjeziPredlozi?.();
    if (!u) { window.postaviBrojace?.(null, null, false); pratiPrijedloge(false); return; }
    // Urednica je onaj tko smije pročitati urednik/provjera (pravilo u Firestoreu).
    F.getDoc(F.doc(db, "urednik", "provjera")).then(
      () => { window.postaviBrojace?.(null, null, true); pratiPrijedloge(true); },
      () => { window.postaviBrojace?.(null, null, false); pratiPrijedloge(false); });
    ref = F.doc(db, "users", u.uid);
    let prvi = true;
    stop = F.onSnapshot(ref, (snap) => {
      const list = snap.exists() ? snap.data().spremljeno || [] : [];
      // prvi put spoji ono što je bilo na uređaju s onim na računu, poslije račun vrijedi
      const novo = window.postaviSpremljene(list, prvi);
      if (prvi) { prvi = false; oblak.spremi(novo); }
    }, () => toast("Spremljeni s računa se trenutno ne mogu učitati."));
  });
  window.osvjeziPrikaz?.();
}
