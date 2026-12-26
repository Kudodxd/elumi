// Vỏ của bản Windows: mở app bằng Python nằm kèm trong thư mục, không hiện cửa sổ dòng lệnh.
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE self, HINSTANCE previous, PWSTR arguments, int show) {
    wchar_t home[32768], command[32768];
    DWORD length = GetModuleFileNameW(NULL, home, 32768);
    while (length && home[length - 1] != L'\\') length--;
    home[length] = 0;
    _snwprintf(command, 32768, L"\"%lspython\\pythonw.exe\" -m man_dich %ls", home, arguments);
    STARTUPINFOW start = {sizeof start};
    PROCESS_INFORMATION app;
    if (!CreateProcessW(NULL, command, NULL, NULL, FALSE, 0, NULL, home, &start, &app)) {
        MessageBoxW(NULL, L"Không mở được Màn Dịch. Hãy giải nén cả thư mục rồi mở lại.", L"Màn Dịch", MB_ICONERROR);
        return 1;
    }
    AllowSetForegroundWindow(app.dwProcessId);
    return 0;
}
