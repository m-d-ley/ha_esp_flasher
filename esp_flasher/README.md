# ESP Flasher (Home-Assistant-Add-on)

Lädt `.bin`-Firmware über die Home-Assistant-Oberfläche hoch und flasht
ESP32- / ESP8266-Mikrocontroller per USB/Seriell mit `esptool`.

## Installation
1. Repository in Home Assistant unter *Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositories* hinzufügen.
2. Add-on "ESP Flasher" installieren und starten.
3. Über die Seitenleiste "ESP Flasher" öffnen (Ingress, kein Port-Forwarding nötig).
4. Mikrocontroller per USB anschließen, Port wählen, optional "Chip erkennen".
5. Firmware hochladen, Offsets prüfen, "Flashen" klicken.

## Hinweise
- Das Add-on benötigt Zugriff auf USB/Seriell (`usb: true`, `uart: true`). Wer das Panel öffnen darf (Admin), kann Geräte flashen.
- Flash-Offsets: ESP32 klassisch `bootloader.bin` 0x1000, `partitions.bin` 0x8000, App 0x10000.
  ESP32-S3/C3/C6 Bootloader bei 0x0. Ein Gesamt-Image (z. B. ESPHome/Tasmota "factory"/"merged") wird bei 0x0 geschrieben.
- Uploads liegen unter `/data/firmware` und bleiben bei Updates erhalten.
- Es werden nur Espressif-Chips unterstützt (esptool). Andere MCUs (STM32, RP2040) bräuchten eigene Tools.
