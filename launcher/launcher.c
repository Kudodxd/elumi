// Vỏ của Màn Dịch.app: chạy run.sh như tiến trình con, nhờ vậy macOS gắn quyền
// Ghi màn hình cho "Màn Dịch" chứ không phải cho Terminal hay Python.
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
static pid_t child = 0;

static void forward(int sig) { if (child > 0) kill(child, sig); }

int main(void) {
    setenv("MANDICH_HOST_APP", "Màn Dịch", 1);
    int log = open(PROJECT_DIR "/man-dich.log", O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (log >= 0) { dup2(log, STDOUT_FILENO); dup2(log, STDERR_FILENO); close(log); }

    char *args[] = {"/bin/bash", PROJECT_DIR "/run.sh", NULL};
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
