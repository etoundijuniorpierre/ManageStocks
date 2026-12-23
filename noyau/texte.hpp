// Lecture et normalisation du texte. Partagé par l'entraînement et l'application :
// les deux doivent découper les noms exactement de la même façon.
#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace tv {

using u32str = std::u32string;

inline u32str depuis_utf8(const char* s, size_t n) {
    u32str r; r.reserve(n);
    for (size_t i = 0; i < n;) {
        unsigned char c = (unsigned char)s[i];
        uint32_t v; int k;
        if (c < 0x80) { v = c; k = 1; }
        else if ((c >> 5) == 6) { v = c & 31; k = 2; }
        else if ((c >> 4) == 14) { v = c & 15; k = 3; }
        else if ((c >> 3) == 30) { v = c & 7; k = 4; }
        else { r.push_back(0xFFFD); i++; continue; }
        if (i + k > n) { r.push_back(0xFFFD); break; }
        bool ok = true;
        for (int j = 1; j < k; j++) {
            unsigned char d = (unsigned char)s[i + j];
            if ((d >> 6) != 2) { ok = false; break; }
            v = (v << 6) | (d & 63);
        }
        if (!ok) { r.push_back(0xFFFD); i++; continue; }
        r.push_back(v); i += k;
    }
    return r;
}
inline u32str depuis_utf8(const std::string& s) { return depuis_utf8(s.data(), s.size()); }

// Lettre de base des caractères latins accentués (U+00C0 à U+017F). 0 = pas de repli.
inline char32_t sans_accent(char32_t c) {
    static const char* t =
        "aaaaaaaceeeeiiiidnooooo\0ouuuuyts"      // C0-DF
        "aaaaaaaceeeeiiiidnooooo\0ouuuuyty"      // E0-FF
        "aaaaaaccccccccddddeeeeeeeeeegggggggghhhhiiiiiiiiiiiijjkkklllllllllln"
        "nnnnnnnnoooooooorrrrrrssssssssttttttuuuuuuuuuuuuwwyyyzzzzzzs";
    if (c >= 0xC0 && c <= 0x17F) return (unsigned char)t[c - 0xC0];
    return 0;
}

inline bool est_chiffre(char32_t c) { return c >= '0' && c <= '9'; }
inline bool est_lettre(char32_t c) {
    if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')) return true;
    if (c >= 0xC0 && c <= 0x24F) return c != 0xD7 && c != 0xF7;
    if (c >= 0x370 && c <= 0x52F) return true;                 // grec, cyrillique
    if (c >= 0x3041 && c <= 0x30FF && c != 0x30FB) return true; // kana
    if (c >= 0x3400 && c <= 0x9FFF) return true;                // idéogrammes
    if (c >= 0xAC00 && c <= 0xD7A3) return true;                // hangul
    if (c == 0x3005) return true;
    return false;
}
inline bool est_cjk(char32_t c) { return c >= 0x3005 && c <= 0xD7A3; }
inline bool est_maj(char32_t c) {
    return (c >= 'A' && c <= 'Z') || (c >= 0xC0 && c <= 0xDE && c != 0xD7);
}
inline char32_t minuscule(char32_t c) {
    if (c >= 'A' && c <= 'Z') return c + 32;
    if (c >= 0xFF01 && c <= 0xFF5E) return minuscule(c - 0xFEE0);  // pleine chasse
    if (char32_t b = sans_accent(c)) return b;
    if (c >= 0x410 && c <= 0x42F) return c + 32;
    return c;
}

// Mots d'un titre, en minuscules sans accent ni ponctuation. "½" devient "1 2".
inline std::vector<u32str> mots(const u32str& s) {
    std::vector<u32str> r; u32str m;
    auto fin = [&] { if (!m.empty()) { r.push_back(m); m.clear(); } };
    for (size_t i = 0; i < s.size(); i++) {
        char32_t c = s[i];
        if (c == 0xBD) { fin(); r.push_back(U"1"); r.push_back(U"2"); continue; }
        if (c == '\'' || c == 0x2019 || c == 0x2018 || c == '`' || c == 0xB4) continue;  // don't -> dont
        if (c == '&') { fin(); r.push_back(U"and"); continue; }
        char32_t d = minuscule(c);
        if (est_lettre(d) || est_chiffre(d)) m.push_back(d); else fin();
    }
    fin();
    return r;
}

// Clé de comparaison : sans espaces, voyelles longues du japonais réduites, particule "wo" -> "o".
inline u32str cle(const std::vector<u32str>& ms) {
    u32str t;
    for (auto& m : ms) t += (m == U"wo") ? u32str(U"o") : m;
    u32str r;
    for (char32_t c : t) {
        if (!r.empty()) {
            char32_t p = r.back();
            if ((c == 'u' && (p == 'o' || p == 'u')) || (c == 'o' && p == 'o')) continue;
        }
        r.push_back(c);
    }
    return r;
}

inline uint64_t hache(const char32_t* p, size_t n, uint64_t g) {
    uint64_t h = 1469598103934665603ULL ^ (g * 0x9E3779B97F4A7C15ULL);
    for (size_t i = 0; i < n; i++) { h ^= p[i]; h *= 1099511628211ULL; }
    h ^= h >> 32; h *= 0xD6E8FEB86659FD93ULL; h ^= h >> 32;
    return h;
}
inline uint64_t hache(const u32str& s, uint64_t g) { return hache(s.data(), s.size(), g); }

// ---------- Découpage d'un nom de fichier en jetons ----------
struct Jeton { int debut, fin; char genre; };  // genre : L lettres, D chiffres, P autre

inline std::vector<Jeton> decouper(const u32str& s) {
    std::vector<Jeton> r;
    size_t i = 0;
    while (i < s.size()) {
        size_t j = i + 1; char g = 'P';
        if (est_chiffre(s[i])) { g = 'D'; while (j < s.size() && est_chiffre(s[j])) j++; }
        else if (est_lettre(s[i])) {
            g = 'L';
            bool cjk = est_cjk(s[i]);
            while (j < s.size() && est_lettre(s[j]) && est_cjk(s[j]) == cjk) j++;
        }
        r.push_back({(int)i, (int)j, g});
        i = j;
    }
    return r;
}

// Indices (hachés) décrivant chaque jeton pour le réseau.
inline void indices(const u32str& s, const std::vector<Jeton>& js, uint32_t masque,
                    std::vector<std::vector<uint32_t>>& out) {
    size_t n = js.size();
    out.assign(n, {});
    std::vector<u32str> bas(n);
    for (size_t t = 0; t < n; t++)
        for (int k = js[t].debut; k < js[t].fin; k++) bas[t].push_back(minuscule(s[k]));
    // jetons "pleins" voisins, en sautant les séparateurs
    int crochet = 0;
    auto forme = [&](size_t t) -> u32str {
        const Jeton& j = js[t];
        int len = j.fin - j.debut;
        u32str f;
        if (j.genre == 'D') {
            f = U"D"; f.push_back('0' + (len > 9 ? 9 : len));
            if (s[j.debut] == '0') f += U"z";
            if (len == 4) { int v = 0; for (int k = j.debut; k < j.fin; k++) v = v * 10 + (s[k] - '0');
                            if (v >= 1930 && v <= 2035) f += U"annee"; }
        } else if (j.genre == 'L') {
            int maj = 0; for (int k = j.debut; k < j.fin; k++) maj += est_maj(s[k]);
            f = U"L"; f.push_back(maj == 0 ? 'b' : maj == len ? 'M' : (maj == 1 && est_maj(s[j.debut])) ? 'T' : 'x');
            f.push_back('0' + (len > 8 ? 8 : len));
            if (est_cjk(s[j.debut])) f += U"cjk";
        } else f = u32str(1, s[j.debut]);
        return f;
    };
    std::vector<u32str> fo(n);
    for (size_t t = 0; t < n; t++) fo[t] = forme(t);
    auto coarse = [&](size_t t) -> const u32str& { return js[t].genre == 'D' && js[t].fin - js[t].debut <= 2 ? fo[t] : bas[t]; };
    for (size_t t = 0; t < n; t++) {
        auto& o = out[t];
        auto aj = [&](const u32str& x, uint64_t g) { o.push_back((uint32_t)(hache(x, g) & masque)); };
        const u32str& b = bas[t];
        char32_t c0 = s[js[t].debut];
        if (js[t].genre == 'P') {
            if (c0 == '[') crochet = 1; else if (c0 == '(') crochet = 2; else if (c0 == '{') crochet = 3;
        }
        aj(coarse(t), 1);
        aj(fo[t], 2);
        if (js[t].genre == 'L' && b.size() >= 4) {
            aj(b.substr(0, 3), 3); aj(b.substr(b.size() - 3), 4);
        }
        aj(u32str{(char32_t)('0' + crochet), (char32_t)js[t].genre}, 5);
        aj(u32str{(char32_t)('0' + (t < 9 ? t : 9))}, 6);
        size_t r = n - 1 - t; aj(u32str{(char32_t)('0' + (r < 6 ? r : 6))}, 7);
        if (t > 0) aj(coarse(t - 1) + U"\x1f" + coarse(t), 8);
        if (t + 1 < n) aj(coarse(t) + U"\x1f" + coarse(t + 1), 9);
        if (js[t].genre == 'P' && (c0 == ']' || c0 == ')' || c0 == '}')) crochet = 0;
    }
}

}  // namespace tv
