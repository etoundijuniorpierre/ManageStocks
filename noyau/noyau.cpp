// Noyau natif de l'application : parcours du disque, lecture des noms par le réseau,
// recherche de titres, empreintes de fichiers. Interface C, textes en UTF-8.
// Ce module n'écrit jamais sur le disque.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <atomic>
#include <memory>
#include <mutex>
#include <numeric>
#include <shared_mutex>
#include <thread>
#include <unordered_map>
#include "reseau.hpp"
using namespace tv;
#define API extern "C" __declspec(dllexport)

static char* rendre(const std::string& s) {
    char* p = (char*)malloc(s.size() + 1);
    if (p) { memcpy(p, s.data(), s.size()); p[s.size()] = 0; }
    return p;
}
API void tv_liberer(char* p) { free(p); }

static std::wstring large(const char* s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s, -1, nullptr, 0);
    std::wstring w(n > 0 ? n - 1 : 0, 0);
    if (n > 1) MultiByteToWideChar(CP_UTF8, 0, s, -1, &w[0], n);
    return w;
}
static std::string etroit(const wchar_t* w, int len) {
    if (!len) return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, w, len, nullptr, 0, nullptr, nullptr);
    std::string s(n, 0); WideCharToMultiByte(CP_UTF8, 0, w, len, &s[0], n, nullptr, nullptr); return s;
}
static std::wstring etendu(std::wstring p) {   // chemins de plus de 260 caractères
    for (auto& c : p) if (c == L'/') c = L'\\';
    if (p.rfind(L"\\\\?\\", 0) == 0) return p;
    if (p.rfind(L"\\\\", 0) == 0) return L"\\\\?\\UNC\\" + p.substr(2);
    return L"\\\\?\\" + p;
}

// ---------- Parcours : "F|D|L|X  taille  date  chemin relatif" ----------
static void parcourir(const std::wstring& base, const std::wstring& rel, std::string& out) {
    WIN32_FIND_DATAW d;
    HANDLE h = FindFirstFileExW((base + rel + L"*").c_str(), FindExInfoBasic, &d, FindExSearchNameMatch, nullptr, FIND_FIRST_EX_LARGE_FETCH);
    if (h == INVALID_HANDLE_VALUE) {
        if (GetLastError() != ERROR_FILE_NOT_FOUND) out += "X\t0\t0\t" + etroit(rel.data(), (int)rel.size()) + "\n";
        return;
    }
    std::vector<std::wstring> sous;
    do {
        if (!wcscmp(d.cFileName, L".") || !wcscmp(d.cFileName, L"..")) continue;
        bool dos = d.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY, lien = d.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT;
        std::wstring p = rel + d.cFileName;
        unsigned long long t = ((unsigned long long)d.nFileSizeHigh << 32) | d.nFileSizeLow;
        unsigned long long m = ((unsigned long long)d.ftLastWriteTime.dwHighDateTime << 32) | d.ftLastWriteTime.dwLowDateTime;
        out += (dos ? (lien ? "L\t" : "D\t") : "F\t") + std::to_string(t) + "\t" + std::to_string(m) + "\t" + etroit(p.data(), (int)p.size()) + "\n";
        if (dos && !lien) sous.push_back(p + L"\\");     // ne suit pas les jonctions
    } while (FindNextFileW(h, &d));
    FindClose(h);
    for (auto& s : sous) parcourir(base, s, out);
}
API char* tv_parcourir(const char* racine) {
    std::wstring b = etendu(large(racine)); if (b.back() != L'\\') b += L'\\';
    DWORD a = GetFileAttributesW(b.c_str());
    if (a == INVALID_FILE_ATTRIBUTES || !(a & FILE_ATTRIBUTE_DIRECTORY)) return nullptr;
    std::string s; parcourir(b, L"", s); return rendre(s);
}

struct Fichier {
    HANDLE h;
    explicit Fichier(const char* p) { h = CreateFileW(etendu(large(p)).c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, FILE_FLAG_SEQUENTIAL_SCAN, nullptr); }
    ~Fichier() { if (h != INVALID_HANDLE_VALUE) CloseHandle(h); }
};
// Reconnaît une vidéo à ses premiers octets. 0 : inconnu, -1 : illisible.
API int tv_signature(const char* p) {
    Fichier f(p); if (f.h == INVALID_HANDLE_VALUE) return -1;
    unsigned char b[400] = {}; DWORD n = 0; ReadFile(f.h, b, sizeof b, &n, nullptr); if (n < 12) return 0;
    if (!memcmp(b, "\x1A\x45\xDF\xA3", 4)) return 1;
    if (!memcmp(b + 4, "ftyp", 4)) return 2;
    if (!memcmp(b, "RIFF", 4) && !memcmp(b + 8, "AVI ", 4)) return 3;
    if (!memcmp(b, "OggS", 4)) return 4;
    if (b[0] == 0x47 && b[188] == 0x47 && b[376] == 0x47) return 5;
    if (!memcmp(b, "\x30\x26\xB2\x75\x8E\x66\xCF\x11", 8)) return 6;
    if (!memcmp(b, "FLV\x01", 4)) return 7;
    if (!memcmp(b, "\x00\x00\x01\xBA", 4)) return 8;
    return 0;
}
// Empreinte : début, milieu et fin (rapide) ou fichier entier. 0 = illisible.
API unsigned long long tv_empreinte(const char* p, int entier) {
    Fichier f(p); if (f.h == INVALID_HANDLE_VALUE) return 0;
    LARGE_INTEGER t; if (!GetFileSizeEx(f.h, &t)) return 0;
    const DWORD B = 1 << 20; std::vector<uint64_t> buf(B / 8); uint64_t h = 0x9E3779B97F4A7C15ULL ^ (uint64_t)t.QuadPart;
    auto bloc = [&](DWORD n) { memset((char*)buf.data() + n, 0, (8 - n % 8) % 8);
        for (DWORD i = 0; i < (n + 7) / 8; i++) { h ^= buf[i]; h *= 0xD6E8FEB86659FD93ULL; h ^= h >> 32; } };
    DWORD n;
    if (entier || t.QuadPart <= 3 * (long long)B) {
        while (true) { if (!ReadFile(f.h, buf.data(), B, &n, nullptr)) return 0; if (!n) break; bloc(n); }
    } else for (long long o : {0LL, t.QuadPart / 2, t.QuadPart - (long long)B}) {
        LARGE_INTEGER x; x.QuadPart = o; if (!SetFilePointerEx(f.h, x, nullptr, FILE_BEGIN) || !ReadFile(f.h, buf.data(), B, &n, nullptr)) return 0; bloc(n);
    }
    return h ? h : 1;
}

// ---------- Outils ----------
static std::vector<std::string> lignes(const char* t) {
    std::vector<std::string> r; const char* a = t;
    while (*a) { const char* b = strchr(a, '\n'); if (!b) b = a + strlen(a); r.emplace_back(a, b); a = *b ? b + 1 : b; }
    return r;
}
template <class F> static void paralleles(size_t n, F f) {
    size_t k = std::max(1u, std::thread::hardware_concurrency() / 2); k = std::min(k, std::max<size_t>(1, n / 16));
    if (k <= 1) { for (size_t i = 0; i < n; i++) f(i); return; }
    std::atomic<size_t> s{0}; std::vector<std::thread> th;
    for (size_t j = 0; j < k; j++) th.emplace_back([&] { for (size_t i; (i = s.fetch_add(16)) < n;) for (size_t q = i; q < std::min(n, i + 16); q++) f(q); });
    for (auto& t : th) t.join();
}

static std::shared_mutex verrou;
static std::unique_ptr<Lecteur> lecteur;

API int tv_charger(const char* f_lecteur) {
    auto a = std::make_unique<Lecteur>();
    FILE* fp = _wfopen(large(f_lecteur).c_str(), L"rb"); if (!fp) return 1;
    bool ok = charger(*a, fp); fclose(fp); if (!ok) return 2;
    std::unique_lock v(verrou); lecteur = std::move(a); return 0;
}

// Une ligne par nom : "début:fin:étiquette:confiance(%)" pour chaque jeton, positions en caractères.
API char* tv_lire(const char* noms) {
    std::shared_lock v(verrou); if (!lecteur) return nullptr;
    auto ls = lignes(noms); std::vector<std::string> r(ls.size());
    paralleles(ls.size(), [&](size_t i) {
        u32str s = depuis_utf8(ls[i]); auto js = decouper(s); std::vector<float> p; lecteur->lire(s, js, p);
        for (size_t t = 0; t < js.size(); t++) {
            const float* q = &p[t * NB_ETIQ]; int b = (int)(std::max_element(q, q + NB_ETIQ) - q);
            r[i] += std::to_string(js[t].debut) + ":" + std::to_string(js[t].fin) + ":" + ETIQ[b] + ":" + std::to_string((int)(q[b] * 100)) + " ";
        }
    });
    std::string o; for (auto& x : r) { o += x; o += '\n'; } return rendre(o);
}

// ---------- Base de titres ----------
using vue32 = std::u32string_view;
// Tout est rangé bout à bout dans quelques grands tableaux : quatre fois moins de mémoire que des milliers de petits blocs.
struct Base {
    u32str cles, texte;                              // clés des noms ; mots différents
    std::vector<uint32_t> fc{0}, ft{0}, fm{0}, fo;   // où finissent chaque clé, chaque mot, les mots de chaque nom, les noms de chaque mot
    std::vector<uint32_t> mots, ou;                  // mots de chaque nom ; noms qui contiennent chaque mot
    std::vector<uint32_t> tri;                       // noms triés par clé, pour les préfixes
    std::vector<uint32_t> table = std::vector<uint32_t>(1024);     // mot -> numéro + 1
    std::vector<float> poids;
    size_t taille() const { return fc.size() - 1; }
    vue32 cle(size_t i) const { return vue32(cles).substr(fc[i], fc[i + 1] - fc[i]); }
    vue32 mot(size_t w) const { return vue32(texte).substr(ft[w], ft[w + 1] - ft[w]); }
    size_t place(vue32 m) const { size_t h = std::hash<vue32>{}(m), k = table.size() - 1; for (h &= k; table[h] && mot(table[h] - 1) != m;) h = (h + 1) & k; return h; }
    int numero(vue32 m) const { return (int)table[place(m)] - 1; }
    uint32_t ajouter(vue32 m) {
        if (ft.size() * 2 > table.size()) { table.assign(table.size() * 2, 0); for (uint32_t w = 0; w + 1 < ft.size(); w++) table[place(mot(w))] = w + 1; }
        size_t h = place(m); if (!table[h]) { texte += m; ft.push_back((uint32_t)texte.size()); table[h] = (uint32_t)ft.size() - 1; }
        return table[h] - 1;
    }
};
static std::unique_ptr<Base> base;

static u32str reduit(const u32str& m) { return cle({m}); }   // "ou" -> "o" aussi au niveau du mot

API int tv_titres(const char* texte) {                // un nom par ligne
    std::unique_lock v(verrou);
    base.reset(); auto b = std::make_unique<Base>(); std::vector<std::string_view> ls;
    for (const char* a = texte; *a;) { const char* f = strchr(a, '\n'); if (!f) f = a + strlen(a); ls.emplace_back(a, f - a); a = *f ? f + 1 : f; }
    const size_t n = ls.size(), LOT = 4096; std::vector<std::vector<u32str>> ms(LOT); std::vector<u32str> cs(LOT);
    for (size_t d = 0; d < n; d += LOT) {
        const size_t m = std::min(LOT, n - d);
        paralleles(m, [&](size_t i) { ms[i] = mots(depuis_utf8(std::string(ls[d + i]))); cs[i] = cle(ms[i]); for (auto& x : ms[i]) x = reduit(x); });
        for (size_t i = 0; i < m; i++) { b->cles += cs[i]; b->fc.push_back((uint32_t)b->cles.size()); for (auto& x : ms[i]) b->mots.push_back(b->ajouter(x)); b->fm.push_back((uint32_t)b->mots.size()); }
    }
    const size_t w = b->ft.size() - 1; std::vector<uint32_t> vu(w, UINT32_MAX); b->fo.assign(w + 1, 0);
    auto chaque = [&](auto f) { std::fill(vu.begin(), vu.end(), UINT32_MAX); for (uint32_t i = 0; i < n; i++) for (uint32_t k = b->fm[i]; k < b->fm[i + 1]; k++) if (uint32_t x = b->mots[k]; vu[x] != i) { vu[x] = i; f(x, i); } };
    chaque([&](uint32_t x, uint32_t) { b->fo[x + 1]++; });
    std::partial_sum(b->fo.begin(), b->fo.end(), b->fo.begin()); b->ou.resize(b->fo[w]); auto pos = b->fo;
    chaque([&](uint32_t x, uint32_t i) { b->ou[pos[x]++] = i; });
    b->poids.resize(w); for (size_t x = 0; x < w; x++) b->poids[x] = std::log(1.f + (float)n / (1.f + (b->fo[x + 1] - b->fo[x])));
    b->tri.resize(n); std::iota(b->tri.begin(), b->tri.end(), 0u);
    std::sort(b->tri.begin(), b->tri.end(), [&](uint32_t x, uint32_t y) { return b->cle(x) < b->cle(y); });
    for (auto* x : {&b->mots, &b->fc, &b->ft, &b->fm}) x->shrink_to_fit();
    b->cles.shrink_to_fit(); b->texte.shrink_to_fit(); base = std::move(b); return (int)n;
}

static float proximite(vue32 a, vue32 b) {      // 1 - distance d'édition relative
    if (a == b) return 1.f;
    size_t n = a.size(), m = b.size();
    if (!n || !m) return 0.f;
    std::vector<int> l(m + 1); std::iota(l.begin(), l.end(), 0);
    for (size_t i = 1; i <= n; i++) { int d = l[0]; l[0] = (int)i; for (size_t j = 1; j <= m; j++) { int t = l[j]; l[j] = std::min({l[j] + 1, l[j - 1] + 1, d + (a[i - 1] != b[j - 1])}); d = t; } }
    return 1.f - (float)l[m] / std::max(n, m);
}
static bool meme_mot(vue32 a, vue32 b) {
    if (a == b) return true;
    if (std::min(a.size(), b.size()) < 5) return false;
    return proximite(a, b) >= 0.8f;
}
struct Mesures { float lev, cq, cc; int prefixe; };
// cq : part du titre cherché retrouvée dans le candidat ; cc : l'inverse. Les mots rares pèsent plus.
static Mesures comparer(const std::vector<u32str>& q, vue32 kq, const std::vector<vue32>& c, vue32 kc, const std::vector<float>& pq, const std::vector<float>& pc) {
    Mesures r{proximite(kq, kc), 0, 0, 0}; float tq = 1e-6f, tc = 1e-6f;
    std::vector<char> pris(c.size(), 0);
    for (size_t i = 0; i < q.size(); i++) { tq += pq[i]; for (size_t j = 0; j < c.size(); j++) if (!pris[j] && meme_mot(q[i], c[j])) { pris[j] = 1; r.cq += pq[i]; break; } }
    for (size_t j = 0; j < c.size(); j++) { tc += pc[j]; if (pris[j]) r.cc += pc[j]; }
    r.cq /= tq; r.cc /= tc;
    size_t n = std::min(kq.size(), kc.size());
    if (n >= 4 && kc.compare(0, n, kq, 0, n) == 0) r.prefixe = kq.size() <= kc.size() ? 1 : 2;
    return r;
}

// Une ligne par titre : "nom:lev:cq:cc:préfixe" pour les k meilleurs noms (indices dans tv_titres).
API char* tv_chercher(const char* titres, int k) {
    std::shared_lock v(verrou); if (!base) return nullptr;
    const Base& b = *base; size_t n = b.taille(); auto ls = lignes(titres); std::vector<std::string> r(ls.size());
    const float pmax = std::log(1.f + n);
    paralleles(ls.size(), [&](size_t li) {
        auto ms = mots(depuis_utf8(ls[li])); u32str kq = cle(ms); if (kq.empty()) return;
        for (auto& m : ms) m = reduit(m);
        std::vector<float> pq; std::vector<uint32_t> cand;
        std::unordered_map<uint32_t, float> pts;
        for (auto& m : ms) { int w = b.numero(m); float p = w < 0 ? pmax : b.poids[w]; pq.push_back(p);
            if (w >= 0 && b.fo[w + 1] - b.fo[w] < 6000) for (uint32_t o = b.fo[w]; o < b.fo[w + 1]; o++) pts[b.ou[o]] += p; }
        auto garder = [&](std::vector<std::pair<float, uint32_t>>& s, size_t m) { m = std::min(m, s.size()); std::partial_sort(s.begin(), s.begin() + m, s.end(), [](auto& a, auto& c) { return a.first != c.first ? a.first > c.first : a.second < c.second; }); for (size_t i = 0; i < m; i++) cand.push_back(s[i].second); };
        { std::vector<std::pair<float, uint32_t>> s; for (auto& [i, p] : pts) s.push_back({p / (1.f + 0.01f * std::abs((int)b.cle(i).size() - (int)kq.size())), i}); garder(s, 120); }
        if (kq.size() >= 4) { auto it = std::lower_bound(b.tri.begin(), b.tri.end(), kq, [&](uint32_t i, const u32str& q) { return b.cle(i) < vue32(q); });
            for (int c = 0; it != b.tri.end() && c < 80 && b.cle(*it).compare(0, kq.size(), kq) == 0; ++it, ++c) cand.push_back(*it); }
        std::sort(cand.begin(), cand.end()); cand.erase(std::unique(cand.begin(), cand.end()), cand.end());
        std::vector<std::pair<float, std::string>> res;
        for (uint32_t i : cand) {
            std::vector<vue32> mc; std::vector<float> pc; for (uint32_t j = b.fm[i]; j < b.fm[i + 1]; j++) { uint32_t w = b.mots[j]; mc.push_back(b.mot(w)); pc.push_back(b.poids[w]); }
            Mesures m = comparer(ms, kq, mc, b.cle(i), pq, pc); char t[96];
            snprintf(t, sizeof t, "%u:%.3f:%.3f:%.3f:%d", i, m.lev, m.cq, m.cc, m.prefixe);
            res.push_back({std::max(m.lev * 1.2f, 0.6f * m.cq + 0.4f * m.cc) + (m.prefixe == 1 ? 0.3f : 0.f), t});
        }
        std::sort(res.begin(), res.end(), [](auto& a, auto& c) { return a.first > c.first; });
        for (size_t i = 0; i < res.size() && i < (size_t)k; i++) { r[li] += res[i].second; r[li] += ' '; }
    });
    std::string o; for (auto& x : r) { o += x; o += '\n'; } return rendre(o);
}

// Compare deux titres quelconques, même absents de la base. Lignes "a<TAB>b".
API char* tv_comparer(const char* paires) {
    std::shared_lock v(verrou); if (!base) return nullptr;
    const Base& b = *base; const float pmax = std::log(1.f + b.taille()); auto ls = lignes(paires); std::vector<std::string> r(ls.size());
    paralleles(ls.size(), [&](size_t li) {
        size_t t = ls[li].find('\t'); if (t == std::string::npos) return;
        auto qa = mots(depuis_utf8(ls[li].substr(0, t))), qb = mots(depuis_utf8(ls[li].substr(t + 1))); u32str ka = cle(qa), kb = cle(qb);
        auto pd = [&](std::vector<u32str>& ms) { std::vector<float> p; for (auto& m : ms) { m = reduit(m); int w = b.numero(m); p.push_back(w < 0 ? pmax : b.poids[w]); } return p; };
        auto pa = pd(qa), pb = pd(qb); Mesures m = comparer(qa, ka, {qb.begin(), qb.end()}, kb, pa, pb); char s[96];
        snprintf(s, sizeof s, "%.3f:%.3f:%.3f:%d", m.lev, m.cq, m.cc, m.prefixe); r[li] = s;
    });
    std::string o; for (auto& x : r) { o += x; o += '\n'; } return rendre(o);
}
API char* tv_cle(const char* t) {                     // clé de comparaison, une par ligne
    std::string o; for (auto& l : lignes(t)) { for (char32_t c : cle(mots(depuis_utf8(l)))) {
        if (c < 0x80) o += (char)c; else if (c < 0x800) { o += (char)(0xC0 | c >> 6); o += (char)(0x80 | (c & 63)); }
        else if (c < 0x10000) { o += (char)(0xE0 | c >> 12); o += (char)(0x80 | (c >> 6 & 63)); o += (char)(0x80 | (c & 63)); }
        else { o += (char)(0xF0 | c >> 18); o += (char)(0x80 | (c >> 12 & 63)); o += (char)(0x80 | (c >> 6 & 63)); o += (char)(0x80 | (c & 63)); } } o += '\n'; }
    return rendre(o);
}
