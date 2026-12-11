/* FoamStudio.exe - starts <dir>\python\pythonw.exe <dir>\app\run_foamstudio.py [args] */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, LPWSTR args, int show)
{
    wchar_t dir[MAX_PATH], cmd[32768], py[MAX_PATH], wd[MAX_PATH];
    GetModuleFileNameW(NULL, dir, MAX_PATH);
    wchar_t *s = wcsrchr(dir, L'\\');
    if (s) *s = 0;
    BOOL console = (wcsstr(GetCommandLineW(), L"--debug") != NULL);
    swprintf(py, MAX_PATH, L"%ls\\python\\%ls", dir, console ? L"python.exe" : L"pythonw.exe");
    swprintf(wd, MAX_PATH, L"%ls\\app", dir);
    swprintf(cmd, 32768, L"\"%ls\" \"%ls\\app\\run_foamstudio.py\" %ls", py, dir, args ? args : L"");
    STARTUPINFOW si = { sizeof(si) };
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, console ? 0 : CREATE_NO_WINDOW, NULL, wd, &si, &pi)) {
        wchar_t msg[1024];
        swprintf(msg, 1024, L"Could not start FoamStudio:\n%ls\n\nError %lu. Reinstall FoamStudio.", py, GetLastError());
        MessageBoxW(NULL, msg, L"FoamStudio", MB_ICONERROR);
        return 1;
    }
    if (console) WaitForSingleObject(pi.hProcess, INFINITE);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
