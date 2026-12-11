/* MiHAD Workbench başlatıcı: <kurulum>\python\pythonw.exe <kurulum>\run_workbench.py [argümanlar]
   Kullanıcının başka Python kurulumlarından yalıtılır (PYTHONHOME/PYTHONPATH temizlenir, kullanıcı site-packages kapalı). */
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>
#include <stdlib.h>

static void dirname_inplace(wchar_t *p) { wchar_t *s = wcsrchr(p, L'\\'); if (s) *s = 0; }

int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, LPWSTR args, int show) {
    wchar_t root[MAX_PATH * 2], py[MAX_PATH * 2], script[MAX_PATH * 2];
    GetModuleFileNameW(NULL, root, MAX_PATH * 2);
    dirname_inplace(root);
    swprintf(py, MAX_PATH * 2, L"%ls\\python\\pythonw.exe", root);
    swprintf(script, MAX_PATH * 2, L"%ls\\run_workbench.py", root);
    if (GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"Gömülü Python bulunamadı (python\\pythonw.exe). Kurulumu onarın.", L"MiHAD Workbench", MB_ICONERROR);
        return 1;
    }
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"QT_PLUGIN_PATH", NULL);
    SetEnvironmentVariableW(L"QT_QPA_PLATFORM_PLUGIN_PATH", NULL);
    SetEnvironmentVariableW(L"MTAGWB_INSTALLED", L"1");
    size_t n = wcslen(py) + wcslen(script) + (args ? wcslen(args) : 0) + 16;
    wchar_t *cmd = (wchar_t *)calloc(n, sizeof(wchar_t));
    swprintf(cmd, n, L"\"%ls\" \"%ls\" %ls", py, script, args ? args : L"");
    STARTUPINFOW si = { sizeof(si) };
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, root, &si, &pi)) {
        MessageBoxW(NULL, L"MiHAD Workbench başlatılamadı.", L"MiHAD Workbench", MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
