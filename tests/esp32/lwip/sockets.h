/* lwIP has the socket functions of this computer. */
#pragma once
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#define ESP_IDF_VERSION_MAJOR 4
#define lwip_socket ::socket
#define lwip_connect ::connect
#define lwip_close ::close
#define lwip_setsockopt ::setsockopt
#define lwip_ioctl ::ioctl
