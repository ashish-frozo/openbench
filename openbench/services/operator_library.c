/* POSIX adapter for the adjacent frozen OpenBench operator. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

int openbench_run(const char *output_directory, int seed) {
    Dl_info info;
    char path[PATH_MAX], seed_text[32];
    if (!output_directory || !*output_directory ||
        !dladdr((void *)&openbench_run, &info) || !realpath(info.dli_fname, path))
        return -1;
    char *filename = strrchr(path, '/');
    if (!filename || (size_t)(filename - path) + sizeof("/operator") > sizeof(path))
        return -1;
    strcpy(filename, "/operator");
    snprintf(seed_text, sizeof(seed_text), "%d", seed);
    char *args[] = {path, "--out", (char *)output_directory, "--seed", seed_text, NULL};
    pid_t child;
    if (posix_spawn(&child, path, NULL, NULL, args, environ)) return -1;
    int status;
    while (waitpid(child, &status, 0) < 0)
        if (errno != EINTR) return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}
