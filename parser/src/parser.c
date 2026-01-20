/**
 * Log Parser - High-performance C-based log file analyzer
 * 
 * This parser reads log files and extracts error patterns.
 * It's written in C for maximum I/O performance when processing large log files.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_LINE 1024

/**
 * Main entry point for the parser
 * 
 * @param argc Argument count
 * @param argv Argument vector - expects argv[1] to be the log file path
 * @return 0 on success, 1 on error
 */
int main(int argc, char *argv[]) {
    // validate command line args
    if(argc != 2) {
        fprintf(stderr, "Usage: %s <logfile>\n", argv[0]);
        return 1;
    }

    // open the log file for reading
    FILE *file = fopen(argv[1], "r");
    if (!file) {
        perror("Error opening file");
        return 1;
    }

    // init counters
    char line[MAX_LINE];
    int line_count = 0;
    int error_count = 0;

    printf("=== C Parser Started ===\n");


    // read file line by line
    while (fgets(line, sizeof(line), file)) {
        line_count++;
        
        // Pattern matching: look for error keywords (case insensitive approach)
        if(strstr(line, "ERROR") || strstr(line, "error")) {
            error_count++;
            printf("[ERROR] Line %d: %s", line_count, line);
        }
    }

    // cleanup
    fclose(file);

    // output summary statistics
    printf("\n=== Parsing Complete ===\n");
    printf("Total lines: %d\n", line_count);
    printf("Errors found %d\n", error_count);

    return 0;
}