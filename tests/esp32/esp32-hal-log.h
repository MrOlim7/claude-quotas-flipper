/* The messages of the framework, on the error output. */
#pragma once
#include <cstdio>
#define log_e(format, ...) fprintf(stderr, "[E] " format "\n", ##__VA_ARGS__)
#define log_w log_e
#define log_i log_e
#define log_d log_e
#define log_v(...) (void)0
