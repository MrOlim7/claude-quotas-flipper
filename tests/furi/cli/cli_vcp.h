#pragma once

#define RECORD_CLI_VCP "cli_vcp"

typedef struct CliVcp CliVcp;

void cli_vcp_enable(CliVcp* cli);
void cli_vcp_disable(CliVcp* cli);
