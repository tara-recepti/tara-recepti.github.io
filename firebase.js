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
  window.oblak = oblak;
  btn.classList.remove("hide");
  btn.addEventListener("click", async () => {
    if (oblak.korisnik) { await A.signOut(auth); toast("Odjavljena si. Spremljeni ostaju i na ovom uređaju."); }
    else oblak.prijava();
  });

  A.onAuthStateChanged(auth, async (u) => {
    stop?.(); stop = null; ref = null; zadnje = "";
    oblak.korisnik = u ? (u.displayName?.split(" ")[0] || u.email || "ti") : null;
    btn.textContent = u ? `Odjava (${oblak.korisnik})` : "Prijava";
    if (!u) { window.osvjeziPrikaz?.(); return; }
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
