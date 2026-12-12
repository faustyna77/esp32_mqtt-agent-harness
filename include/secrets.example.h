#pragma once

#define ESP32_DEVICE_ID "esp32-001"

// Dane sieci Wi-Fi
static const char WIFI_SSID[] = "TWOJA_SIEC_WIFI";
static const char WIFI_PASSWORD[] = "TWOJE_HASLO_WIFI";

// Dane brokera EMQX Cloud
static const char MQTT_HOST[] = "TWOJ_HOST.emqxsl.com";
static const int MQTT_PORT = 8883;

static const char MQTT_USER[] = "esp32-device";
static const char MQTT_PASS[] = "TWOJE_HASLO_MQTT";

// Certyfikat CA EMQX
static const char ROOT_CA[] =
    "-----BEGIN CERTIFICATE-----\n"
    "TUTAJ_WKLEJ_ZAWARTOSC_CERTYFIKATU\n"
    "-----END CERTIFICATE-----\n";
