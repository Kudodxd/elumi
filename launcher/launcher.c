// Vỏ của Elumi.app: chạy app như tiến trình con, nhờ vậy macOS gắn quyền
// Ghi màn hình cho "Elumi" chứ không phải cho Terminal hay Python.
// build_app.sh dựng với PROJECT_DIR: chạy run.sh trong thư mục mã nguồn.
// launcher/mac/build.sh dựng không có PROJECT_DIR: chạy Python nằm sẵn trong app,
// cài đặt và model ở ~/Library/Application Support/Elumi.
#include <fcntl.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
static pid_t child = 0;

static void forward(int sig) { if (child > 0) kill(child, sig); }

static char *join(const char *folder, const char *name) {
    char *path = NULL;
    if (asprintf(&path, "%s/%s", folder, name) < 0) exit(1);
    return path;
}

int main(void) {
    setenv("MANDICH_HOST_APP", "Elumi", 1);
#ifdef PROJECT_DIR
    char *home = PROJECT_DIR;
    char *args[] = {"/bin/bash", PROJECT_DIR "/run.sh", NULL};
#else
    char here[PATH_MAX], real[PATH_MAX];
    uint32_t size = sizeof here;
    if (_NSGetExecutablePath(here, &size) != 0 || !realpath(here, real)) return 1;
    for (int i = 0; i < 2; i++) *strrchr(real, '/') = 0;  // bỏ MacOS/elumi, còn lại Contents
    char *resources = join(real, "Resources"), *user = getenv("HOME");
    if (!user || chdir(join(resources, "app")) != 0) return 1;
    setenv("MANDICH_HOME", join(user, "Library/Application Support/Elumi"), 0);
    char *home = getenv("MANDICH_HOME");
    mkdir(home, 0700);
    setenv("MANDICH_MODELS", join(home, "models"), 0);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);  // ghi thêm file vào trong app thì hỏng chữ ký
    setenv("PYTHONNOUSERSITE", "1", 1);
    unsetenv("PYTHONHOME");
    unsetenv("PYTHONPATH");
    char *args[] = {join(resources, "python/bin/python3"), "-m", "man_dich", NULL};
#endif
    int log = open(join(home, "elumi.log"), O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (log >= 0) { dup2(log, STDOUT_FILENO); dup2(log, STDERR_FILENO); close(log); }

    if (posix_spawn(&child, args[0], NULL, NULL, args, environ) != 0) {
        perror("posix_spawn");
        return 1;
    }
    signal(SIGTERM, forward);
    signal(SIGINT, forward);
    int status = 0;
    while (waitpid(child, &status, 0) < 0) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
