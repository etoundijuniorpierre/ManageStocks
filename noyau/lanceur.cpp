// Trieur.exe : ouvre l'application avec le Python rangé dans « moteur », sans rien installer.
#include <windows.h>
#include <string>

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    std::wstring ici(32768, L'\0');
    ici.resize(GetModuleFileNameW(nullptr, ici.data(), static_cast<DWORD>(ici.size())));
    const std::wstring moteur = ici.substr(0, ici.find_last_of(L'\\')) + L"\\moteur\\python313.dll";
    std::wstring souci = L"Le dossier « moteur » doit rester à côté de Trieur.exe.\n\nDécompressez toute l'archive dans un dossier, puis ouvrez Trieur.exe.";
    if (GetFileAttributesW(moteur.c_str()) == INVALID_FILE_ATTRIBUTES) {
        // archive non décompressée, ou exe déplacé seul
    } else if (HMODULE m = LoadLibraryExW(moteur.c_str(), nullptr, LOAD_WITH_ALTERED_SEARCH_PATH)) {
        using Principal = int (*)(int, wchar_t **);
        if (auto lancer = reinterpret_cast<Principal>(reinterpret_cast<void *>(GetProcAddress(m, "Py_Main")))) {
            std::wstring a[] = {ici, L"-X", L"utf8", L"-m", L"trieur"};
            wchar_t *args[] = {a[0].data(), a[1].data(), a[2].data(), a[3].data(), a[4].data(), nullptr};
            return lancer(5, args);
        }
    } else {
        souci = L"Trieur ne peut pas démarrer (erreur " + std::to_wstring(GetLastError()) + L").\n\nIl faut Windows 10 ou 11, en 64 bits. Si c'est le cas, décompressez à nouveau toute l'archive : un fichier manque, ou l'antivirus l'a bloqué.";
    }
    MessageBoxW(nullptr, souci.c_str(), L"Trieur", MB_ICONWARNING);
    return 1;
}
