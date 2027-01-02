// Shepherd sidebar script, part 1 of 12 (core): state, API, i18n, naming, theme, data, sorting, ticked devices.
// Plain scripts with no build step: they share one global scope and index.html loads them in order.
"use strict";
  const REPO = "https://github.com/tempus2016/z2m-device-tracker";
  // Battery shop link (Settings > Battery brands): a store search URL with {type}. Empty hides the cart buttons.
  const shopLink = (type) => { const u = state.data?.options?.battery_shop_url || ""; return /^https?:\/\//i.test(u) && u.includes("{type}") ? u.replaceAll("{type}", encodeURIComponent(type)) : ""; };
  const SUPPORT = "https://www.buymeacoffee.com/johnmackinnon";
  const TRANSLATIONS_PAGE = "https://tempus2016.github.io/z2m-device-tracker/translations.html";
  const CHANNEL_GUIDE = "https://tempus2016.github.io/z2m-device-tracker/network-map.html#zigbee-channel-and-wi-fi";
  const LINKS = [["https://tempus2016.github.io/z2m-device-tracker/", "links.wiki"], [REPO, "links.github"], [`${REPO}/releases`, "links.releases"]];
  const MDI = {"tablet":"M19,18H5V6H19M21,4H3C1.89,4 1,4.89 1,6V18A2,2 0 0,0 3,20H21A2,2 0 0,0 23,18V6C23,4.89 22.1,4 21,4Z","check-circle":"M12 2C6.5 2 2 6.5 2 12S6.5 22 12 22 22 17.5 22 12 17.5 2 12 2M10 17L5 12L6.41 10.59L10 14.17L17.59 6.58L19 8L10 17Z","account":"M12,4A4,4 0 0,1 16,8A4,4 0 0,1 12,12A4,4 0 0,1 8,8A4,4 0 0,1 12,4M12,14C16.42,14 20,15.79 20,18V20H4V18C4,15.79 7.58,14 12,14Z","bluetooth":"M14.88,16.29L13,18.17V14.41M13,5.83L14.88,7.71L13,9.58M17.71,7.71L12,2H11V9.58L6.41,5L5,6.41L10.59,12L5,17.58L6.41,19L11,14.41V22H12L17.71,16.29L13.41,12L17.71,7.71Z","webhook":"M10.46,19C9,21.07 6.15,21.59 4.09,20.15C2.04,18.71 1.56,15.84 3,13.75C3.87,12.5 5.21,11.83 6.58,11.77L6.63,13.2C5.72,13.27 4.84,13.74 4.27,14.56C3.27,16 3.58,17.94 4.95,18.91C6.33,19.87 8.26,19.5 9.26,18.07C9.57,17.62 9.75,17.13 9.82,16.63V15.62L15.4,15.58L15.47,15.47C16,14.55 17.15,14.23 18.05,14.75C18.95,15.27 19.26,16.43 18.73,17.35C18.2,18.26 17.04,18.58 16.14,18.06C15.73,17.83 15.44,17.46 15.31,17.04L11.24,17.06C11.13,17.73 10.87,18.38 10.46,19M17.74,11.86C20.27,12.17 22.07,14.44 21.76,16.93C21.45,19.43 19.15,21.2 16.62,20.89C15.13,20.71 13.9,19.86 13.19,18.68L14.43,17.96C14.92,18.73 15.75,19.28 16.75,19.41C18.5,19.62 20.05,18.43 20.26,16.76C20.47,15.09 19.23,13.56 17.5,13.35C16.96,13.29 16.44,13.36 15.97,13.53L15.12,13.97L12.54,9.2H12.32C11.26,9.16 10.44,8.29 10.47,7.25C10.5,6.21 11.4,5.4 12.45,5.44C13.5,5.5 14.33,6.35 14.3,7.39C14.28,7.83 14.11,8.23 13.84,8.54L15.74,12.05C16.36,11.85 17.04,11.78 17.74,11.86M8.25,9.14C7.25,6.79 8.31,4.1 10.62,3.12C12.94,2.14 15.62,3.25 16.62,5.6C17.21,6.97 17.09,8.47 16.42,9.67L15.18,8.95C15.6,8.14 15.67,7.15 15.27,6.22C14.59,4.62 12.78,3.85 11.23,4.5C9.67,5.16 8.97,7 9.65,8.6C9.93,9.26 10.4,9.77 10.97,10.11L11.36,10.32L8.29,15.31C8.32,15.36 8.36,15.42 8.39,15.5C8.88,16.41 8.54,17.56 7.62,18.05C6.71,18.54 5.56,18.18 5.06,17.24C4.57,16.31 4.91,15.16 5.83,14.67C6.22,14.46 6.65,14.41 7.06,14.5L9.37,10.73C8.9,10.3 8.5,9.76 8.25,9.14Z","send-outline":"M4 6.03L11.5 9.25L4 8.25L4 6.03M11.5 14.75L4 17.97V15.75L11.5 14.75M2 3L2 10L17 12L2 14L2 21L23 12L2 3Z","bell-ring-outline":"M10,21H14A2,2 0 0,1 12,23A2,2 0 0,1 10,21M21,19V20H3V19L5,17V11C5,7.9 7.03,5.17 10,4.29C10,4.19 10,4.1 10,4A2,2 0 0,1 12,2A2,2 0 0,1 14,4C14,4.1 14,4.19 14,4.29C16.97,5.17 19,7.9 19,11V17L21,19M17,11A5,5 0 0,0 12,6A5,5 0 0,0 7,11V18H17V11M19.75,3.19L18.33,4.61C20.04,6.3 21,8.6 21,11H23C23,8.07 21.84,5.25 19.75,3.19M1,11H3C3,8.6 3.96,6.3 5.67,4.61L4.25,3.19C2.16,5.25 1,8.07 1,11Z","checkbox-marked-outline":"M19,19H5V5H15V3H5C3.89,3 3,3.89 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V11H19M7.91,10.08L6.5,11.5L11,16L21,6L19.59,4.58L11,13.17L7.91,10.08Z","radar":"M19.07,4.93L17.66,6.34C19.1,7.79 20,9.79 20,12A8,8 0 0,1 12,20A8,8 0 0,1 4,12C4,7.92 7.05,4.56 11,4.07V6.09C8.16,6.57 6,9.03 6,12A6,6 0 0,0 12,18A6,6 0 0,0 18,12C18,10.34 17.33,8.84 16.24,7.76L14.83,9.17C15.55,9.9 16,10.9 16,12A4,4 0 0,1 12,16A4,4 0 0,1 8,12C8,10.14 9.28,8.59 11,8.14V10.28C10.4,10.63 10,11.26 10,12A2,2 0 0,0 12,14A2,2 0 0,0 14,12C14,11.26 13.6,10.62 13,10.28V2H12A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12C22,9.24 20.88,6.74 19.07,4.93Z","delete-sweep":"M15,16H19V18H15V16M15,8H22V10H15V8M15,12H21V14H15V12M3,18A2,2 0 0,0 5,20H11A2,2 0 0,0 13,18V8H3V18M14,5H11L10,4H6L5,5H2V7H14V5Z","archive-outline":"M20 21H4V10H6V19H18V10H20V21M3 3H21V9H3V3M9.5 11H14.5C14.78 11 15 11.22 15 11.5V13H9V11.5C9 11.22 9.22 11 9.5 11M5 5V7H19V5H5Z","archive-arrow-up-outline":"M20 21H4V10H6V19H18V10H20V21M3 3H21V9H3V3M10.5 17V14H8L12 10L16 14H13.5V17M5 5V7H19V5","folder-plus-outline":"M13 19C13 19.34 13.04 19.67 13.09 20H4C2.9 20 2 19.11 2 18V6C2 4.89 2.89 4 4 4H10L12 6H20C21.1 6 22 6.89 22 8V13.81C21.39 13.46 20.72 13.22 20 13.09V8H4V18H13.09C13.04 18.33 13 18.66 13 19M20 18V15H18V18H15V20H18V23H20V20H23V18H20Z","bug-outline":"M20,8H17.19C16.74,7.2 16.12,6.5 15.37,6L17,4.41L15.59,3L13.42,5.17C12.96,5.06 12.5,5 12,5C11.5,5 11.05,5.06 10.59,5.17L8.41,3L7,4.41L8.62,6C7.87,6.5 7.26,7.21 6.81,8H4V10H6.09C6.04,10.33 6,10.66 6,11V12H4V14H6V15C6,15.34 6.04,15.67 6.09,16H4V18H6.81C7.85,19.79 9.78,21 12,21C14.22,21 16.15,19.79 17.19,18H20V16H17.91C17.96,15.67 18,15.34 18,15V14H20V12H18V11C18,10.66 17.96,10.33 17.91,10H20V8M16,15A4,4 0 0,1 12,19A4,4 0 0,1 8,15V11A4,4 0 0,1 12,7A4,4 0 0,1 16,11V15M14,10V12H10V10H14M10,14H14V16H10V14Z","arrow-left":"M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z","heart-outline":"M12.1,18.55L12,18.65L11.89,18.55C7.14,14.24 4,11.39 4,8.5C4,6.5 5.5,5 7.5,5C9.04,5 10.54,6 11.07,7.36H12.93C13.46,6 14.96,5 16.5,5C18.5,5 20,6.5 20,8.5C20,11.39 16.86,14.24 12.1,18.55M16.5,3C14.76,3 13.09,3.81 12,5.08C10.91,3.81 9.24,3 7.5,3C4.42,3 2,5.41 2,8.5C2,12.27 5.4,15.36 10.55,20.03L12,21.35L13.45,20.03C18.6,15.36 22,12.27 22,8.5C22,5.41 19.58,3 16.5,3Z","cart-outline":"M17,18A2,2 0 0,1 19,20A2,2 0 0,1 17,22C15.89,22 15,21.1 15,20C15,18.89 15.89,18 17,18M1,2H4.27L5.21,4H20A1,1 0 0,1 21,5C21,5.17 20.95,5.34 20.88,5.5L17.3,11.97C16.96,12.58 16.3,13 15.55,13H8.1L7.2,14.63L7.17,14.75A0.25,0.25 0 0,0 7.42,15H19V17H7C5.89,17 5,16.1 5,15C5,14.65 5.09,14.32 5.24,14.04L6.6,11.59L3,4H1V2M7,18A2,2 0 0,1 9,20A2,2 0 0,1 7,22C5.89,22 5,21.1 5,20C5,18.89 5.89,18 7,18M16,11L18.78,6H6.14L8.5,11H16Z","tune":"M3,17V19H9V17H3M3,5V7H13V5H3M13,21V19H21V17H13V15H11V21H13M7,9V11H3V13H7V15H9V9H7M21,13V11H11V13H21M15,9H17V7H21V5H17V3H15V9Z","alert-circle":"M13,13H11V7H13M13,17H11V15H13M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2Z","alert":"M13 14H11V9H13M13 18H11V16H13M1 21H23L12 2L1 21Z","arrow-down":"M11,4H13V16L18.5,10.5L19.92,11.92L12,19.84L4.08,11.92L5.5,10.5L11,16V4Z","arrow-up":"M13,20H11V8L5.5,13.5L4.08,12.08L12,4.16L19.92,12.08L18.5,13.5L13,8V20Z","battery-alert-variant-outline":"M14 20H6V6H14M14.67 4H13V2H7V4H5.33C4.6 4 4 4.6 4 5.33V20.67C4 21.4 4.6 22 5.33 22H14.67C15.4 22 16 21.4 16 20.67V5.33C16 4.6 15.4 4 14.67 4M21 7H19V13H21V8M21 15H19V17H21V15Z","battery-sync":"M13.54 22H7.33C6.6 22 6 21.4 6 20.67V5.33C6 4.6 6.6 4 7.33 4H9V2H15V4H16.67C17.4 4 18 4.6 18 5.33V12C14.69 12 12 14.69 12 18C12 19.54 12.58 20.94 13.54 22M18 13L20.25 15.25L18 17.5V16C16.15 16 14.94 17.96 15.76 19.62L14.67 20.71C12.91 18.05 14.81 14.5 18 14.5V13M18 24L15.75 21.75L18 19.5V21C19.85 21 21.06 19.04 20.24 17.38L21.33 16.29C23.09 18.95 21.19 22.5 18 22.5V24","battery":"M16.67,4H15V2H9V4H7.33A1.33,1.33 0 0,0 6,5.33V20.67C6,21.4 6.6,22 7.33,22H16.67A1.33,1.33 0 0,0 18,20.67V5.33C18,4.6 17.4,4 16.67,4Z","bell-off":"M20.84,22.73L18.11,20H3V19L5,17V11C5,9.86 5.29,8.73 5.83,7.72L1.11,3L2.39,1.73L22.11,21.46L20.84,22.73M19,15.8V11C19,7.9 16.97,5.17 14,4.29C14,4.19 14,4.1 14,4A2,2 0 0,0 12,2A2,2 0 0,0 10,4C10,4.1 10,4.19 10,4.29C9.39,4.47 8.8,4.74 8.26,5.09L19,15.8M12,23A2,2 0 0,0 14,21H10A2,2 0 0,0 12,23Z","bell":"M21,19V20H3V19L5,17V11C5,7.9 7.03,5.17 10,4.29C10,4.19 10,4.1 10,4A2,2 0 0,1 12,2A2,2 0 0,1 14,4C14,4.1 14,4.19 14,4.29C16.97,5.17 19,7.9 19,11V17L21,19M14,21A2,2 0 0,1 12,23A2,2 0 0,1 10,21","calendar-clock":"M15,13H16.5V15.82L18.94,17.23L18.19,18.53L15,16.69V13M19,8H5V19H9.67C9.24,18.09 9,17.07 9,16A7,7 0 0,1 16,9C17.07,9 18.09,9.24 19,9.67V8M5,21C3.89,21 3,20.1 3,19V5C3,3.89 3.89,3 5,3H6V1H8V3H16V1H18V3H19A2,2 0 0,1 21,5V11.1C22.24,12.36 23,14.09 23,16A7,7 0 0,1 16,23C14.09,23 12.36,22.24 11.1,21H5M16,11.15A4.85,4.85 0 0,0 11.15,16C11.15,18.68 13.32,20.85 16,20.85A4.85,4.85 0 0,0 20.85,16C20.85,13.32 18.68,11.15 16,11.15Z","cellphone-wireless":"M20.07,4.93C21.88,6.74 23,9.24 23,12C23,14.76 21.88,17.26 20.07,19.07L18.66,17.66C20.11,16.22 21,14.22 21,12C21,9.79 20.11,7.78 18.66,6.34L20.07,4.93M17.24,7.76C18.33,8.85 19,10.35 19,12C19,13.65 18.33,15.15 17.24,16.24L15.83,14.83C16.55,14.11 17,13.11 17,12C17,10.89 16.55,9.89 15.83,9.17L17.24,7.76M13,10A2,2 0 0,1 15,12A2,2 0 0,1 13,14A2,2 0 0,1 11,12A2,2 0 0,1 13,10M11.5,1A2.5,2.5 0 0,1 14,3.5V8H12V4H3V19H12V16H14V20.5A2.5,2.5 0 0,1 11.5,23H3.5A2.5,2.5 0 0,1 1,20.5V3.5A2.5,2.5 0 0,1 3.5,1H11.5Z","check":"M21,7L9,19L3.5,13.5L4.91,12.09L9,16.17L19.59,5.59L21,7Z","chevron-down":"M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z","chevron-right":"M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z","chevron-up":"M7.41,15.41L12,10.83L16.59,15.41L18,14L12,8L6,14L7.41,15.41Z","chip":"M6,4H18V5H21V7H18V9H21V11H18V13H21V15H18V17H21V19H18V20H6V19H3V17H6V15H3V13H6V11H3V9H6V7H3V5H6V4M11,15V18H12V15H11M13,15V18H14V15H13M15,15V18H16V15H15Z","close":"M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z","cog":"M12,15.5A3.5,3.5 0 0,1 8.5,12A3.5,3.5 0 0,1 12,8.5A3.5,3.5 0 0,1 15.5,12A3.5,3.5 0 0,1 12,15.5M19.43,12.97C19.47,12.65 19.5,12.33 19.5,12C19.5,11.67 19.47,11.34 19.43,11L21.54,9.37C21.73,9.22 21.78,8.95 21.66,8.73L19.66,5.27C19.54,5.05 19.27,4.96 19.05,5.05L16.56,6.05C16.04,5.66 15.5,5.32 14.87,5.07L14.5,2.42C14.46,2.18 14.25,2 14,2H10C9.75,2 9.54,2.18 9.5,2.42L9.13,5.07C8.5,5.32 7.96,5.66 7.44,6.05L4.95,5.05C4.73,4.96 4.46,5.05 4.34,5.27L2.34,8.73C2.21,8.95 2.27,9.22 2.46,9.37L4.57,11C4.53,11.34 4.5,11.67 4.5,12C4.5,12.33 4.53,12.65 4.57,12.97L2.46,14.63C2.27,14.78 2.21,15.05 2.34,15.27L4.34,18.73C4.46,18.95 4.73,19.03 4.95,18.95L7.44,17.94C7.96,18.34 8.5,18.68 9.13,18.93L9.5,21.58C9.54,21.82 9.75,22 10,22H14C14.25,22 14.46,21.82 14.5,21.58L14.87,18.93C15.5,18.67 16.04,18.34 16.56,17.94L19.05,18.95C19.27,19.03 19.54,18.95 19.66,18.73L21.66,15.27C21.78,15.05 21.73,14.78 21.54,14.63L19.43,12.97Z","content-copy":"M19,21H8V7H19M19,5H8A2,2 0 0,0 6,7V21A2,2 0 0,0 8,23H19A2,2 0 0,0 21,21V7A2,2 0 0,0 19,5M16,1H4A2,2 0 0,0 2,3V17H4V3H16V1Z","delete":"M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z","door":"M8,3C6.89,3 6,3.89 6,5V21H18V5C18,3.89 17.11,3 16,3H8M8,5H16V19H8V5M13,11V13H15V11H13Z","dots-vertical":"M12,16A2,2 0 0,1 14,18A2,2 0 0,1 12,20A2,2 0 0,1 10,18A2,2 0 0,1 12,16M12,10A2,2 0 0,1 14,12A2,2 0 0,1 12,14A2,2 0 0,1 10,12A2,2 0 0,1 12,10M12,4A2,2 0 0,1 14,6A2,2 0 0,1 12,8A2,2 0 0,1 10,6A2,2 0 0,1 12,4Z","download":"M5,20H19V18H5M19,9H15V3H9V9H5L12,16L19,9Z","filter-variant":"M6,13H18V11H6M3,6V8H21V6M10,18H14V16H10V18Z","gesture-tap-button":"M13 5C15.21 5 17 6.79 17 9C17 10.5 16.2 11.77 15 12.46V11.24C15.61 10.69 16 9.89 16 9C16 7.34 14.66 6 13 6S10 7.34 10 9C10 9.89 10.39 10.69 11 11.24V12.46C9.8 11.77 9 10.5 9 9C9 6.79 10.79 5 13 5M20 20.5C19.97 21.32 19.32 21.97 18.5 22H13C12.62 22 12.26 21.85 12 21.57L8 17.37L8.74 16.6C8.93 16.39 9.2 16.28 9.5 16.28H9.7L12 18V9C12 8.45 12.45 8 13 8S14 8.45 14 9V13.47L15.21 13.6L19.15 15.79C19.68 16.03 20 16.56 20 17.14V20.5M20 2H4C2.9 2 2 2.9 2 4V12C2 13.11 2.9 14 4 14H8V12L4 12L4 4H20L20 12H18V14H20V13.96L20.04 14C21.13 14 22 13.09 22 12V4C22 2.9 21.11 2 20 2Z","heart-pulse":"M7.5,4A5.5,5.5 0 0,0 2,9.5C2,10 2.09,10.5 2.22,11H6.3L7.57,7.63C7.87,6.83 9.05,6.75 9.43,7.63L11.5,13L12.09,11.58C12.22,11.25 12.57,11 13,11H21.78C21.91,10.5 22,10 22,9.5A5.5,5.5 0 0,0 16.5,4C14.64,4 13,4.93 12,6.34C11,4.93 9.36,4 7.5,4V4M3,12.5A1,1 0 0,0 2,13.5A1,1 0 0,0 3,14.5H5.44L11,20C12,20.9 12,20.9 13,20L18.56,14.5H21A1,1 0 0,0 22,13.5A1,1 0 0,0 21,12.5H13.4L12.47,14.8C12.07,15.81 10.92,15.67 10.55,14.83L8.5,9.5L7.54,11.83C7.39,12.21 7.05,12.5 6.6,12.5H3Z","help-circle-outline":"M11,18H13V16H11V18M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,6A4,4 0 0,0 8,10H10A2,2 0 0,1 12,8A2,2 0 0,1 14,10C14,12 11,11.75 11,15H13C13,12.75 16,12.5 16,10A4,4 0 0,0 12,6Z","history":"M13.5,8H12V13L16.28,15.54L17,14.33L13.5,12.25V8M13,3A9,9 0 0,0 4,12H1L4.96,16.03L9,12H6A7,7 0 0,1 13,5A7,7 0 0,1 20,12A7,7 0 0,1 13,19C11.07,19 9.32,18.21 8.06,16.94L6.64,18.36C8.27,20 10.5,21 13,21A9,9 0 0,0 22,12A9,9 0 0,0 13,3","home-assistant":"M21.8,13H20V21H13V17.67L15.79,14.88L16.5,15C17.66,15 18.6,14.06 18.6,12.9C18.6,11.74 17.66,10.8 16.5,10.8A2.1,2.1 0 0,0 14.4,12.9L14.5,13.61L13,15.13V9.65C13.66,9.29 14.1,8.6 14.1,7.8A2.1,2.1 0 0,0 12,5.7A2.1,2.1 0 0,0 9.9,7.8C9.9,8.6 10.34,9.29 11,9.65V15.13L9.5,13.61L9.6,12.9A2.1,2.1 0 0,0 7.5,10.8A2.1,2.1 0 0,0 5.4,12.9A2.1,2.1 0 0,0 7.5,15L8.21,14.88L11,17.67V21H4V13H2.25C1.83,13 1.42,13 1.42,12.79C1.43,12.57 1.85,12.15 2.28,11.72L11,3C11.33,2.67 11.67,2.33 12,2.33C12.33,2.33 12.67,2.67 13,3L17,7V6H19V9L21.78,11.78C22.18,12.18 22.59,12.59 22.6,12.8C22.6,13 22.2,13 21.8,13M7.5,12A0.9,0.9 0 0,1 8.4,12.9A0.9,0.9 0 0,1 7.5,13.8A0.9,0.9 0 0,1 6.6,12.9A0.9,0.9 0 0,1 7.5,12M16.5,12C17,12 17.4,12.4 17.4,12.9C17.4,13.4 17,13.8 16.5,13.8A0.9,0.9 0 0,1 15.6,12.9A0.9,0.9 0 0,1 16.5,12M12,6.9C12.5,6.9 12.9,7.3 12.9,7.8C12.9,8.3 12.5,8.7 12,8.7C11.5,8.7 11.1,8.3 11.1,7.8C11.1,7.3 11.5,6.9 12,6.9Z","information-outline":"M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z","lan-disconnect":"M4,1C2.89,1 2,1.89 2,3V7C2,8.11 2.89,9 4,9H1V11H13V9H10C11.11,9 12,8.11 12,7V3C12,1.89 11.11,1 10,1H4M4,3H10V7H4V3M14,13C12.89,13 12,13.89 12,15V19C12,20.11 12.89,21 14,21H11V23H23V21H20C21.11,21 22,20.11 22,19V15C22,13.89 21.11,13 20,13H14M3.88,13.46L2.46,14.88L4.59,17L2.46,19.12L3.88,20.54L6,18.41L8.12,20.54L9.54,19.12L7.41,17L9.54,14.88L8.12,13.46L6,15.59L3.88,13.46M14,15H20V19H14V15Z","light-switch":"M8 6V18H16V6H8M14 10H10V8H14V10M19.4 1.6C19 1.2 18.5 1 18 1H6C5.5 1 5 1.2 4.6 1.6C4.2 2 4 2.5 4 3V21C4 21.5 4.2 22 4.6 22.4C5 22.8 5.5 23 6 23H18C18.5 23 19 22.8 19.4 22.4C19.8 22 20 21.5 20 21V3C20 2.5 19.8 2 19.4 1.6M18 21H6V3H18V21Z","lightbulb-on-outline":"M20,11H23V13H20V11M1,11H4V13H1V11M13,1V4H11V1H13M4.92,3.5L7.05,5.64L5.63,7.05L3.5,4.93L4.92,3.5M16.95,5.63L19.07,3.5L20.5,4.93L18.37,7.05L16.95,5.63M12,6A6,6 0 0,1 18,12C18,14.22 16.79,16.16 15,17.2V19A1,1 0 0,1 14,20H10A1,1 0 0,1 9,19V17.2C7.21,16.16 6,14.22 6,12A6,6 0 0,1 12,6M14,21V22A1,1 0 0,1 13,23H11A1,1 0 0,1 10,22V21H14M11,18H13V15.87C14.73,15.43 16,13.86 16,12A4,4 0 0,0 12,8A4,4 0 0,0 8,12C8,13.86 9.27,15.43 11,15.87V18Z","cash":"M3,6H21V18H3V6M12,9A3,3 0 0,1 15,12A3,3 0 0,1 12,15A3,3 0 0,1 9,12A3,3 0 0,1 12,9M7,8A2,2 0 0,1 5,10V14A2,2 0 0,1 7,16H17A2,2 0 0,1 19,14V10A2,2 0 0,1 17,8H7Z","printer":"M18,3H6V7H18M19,12A1,1 0 0,1 18,11A1,1 0 0,1 19,10A1,1 0 0,1 20,11A1,1 0 0,1 19,12M16,19H8V14H16M19,8H5A3,3 0 0,0 2,11V17H6V21H18V17H22V11A3,3 0 0,0 19,8Z","lightbulb":"M12,2A7,7 0 0,0 5,9C5,11.38 6.19,13.47 8,14.74V17A1,1 0 0,0 9,18H15A1,1 0 0,0 16,17V14.74C17.81,13.47 19,11.38 19,9A7,7 0 0,0 12,2M9,21A1,1 0 0,0 10,22H14A1,1 0 0,0 15,21V20H9V21Z","link-variant-off":"M2,5.27L3.28,4L20,20.72L18.73,22L13.9,17.17L11.29,19.78C9.34,21.73 6.17,21.73 4.22,19.78C2.27,17.83 2.27,14.66 4.22,12.71L5.71,11.22C5.7,12.04 5.83,12.86 6.11,13.65L5.64,14.12C4.46,15.29 4.46,17.19 5.64,18.36C6.81,19.54 8.71,19.54 9.88,18.36L12.5,15.76L10.88,14.15C11.25,14.54 11.25,15.17 10.86,15.56C10.47,15.95 9.84,15.95 9.45,15.56C8.17,14.28 7.5,12.6 7.47,10.92L2,5.27M12.71,4.22C14.66,2.27 17.83,2.27 19.78,4.22C21.73,6.17 21.73,9.34 19.78,11.29L18.29,12.78C18.3,11.96 18.17,11.14 17.89,10.36L18.36,9.88C19.54,8.71 19.54,6.81 18.36,5.64C17.19,4.46 15.29,4.46 14.12,5.64L11.04,8.72L9.63,7.31L12.71,4.22Z","link-variant":"M10.59,13.41C11,13.8 11,14.44 10.59,14.83C10.2,15.22 9.56,15.22 9.17,14.83C7.22,12.88 7.22,9.71 9.17,7.76V7.76L12.71,4.22C14.66,2.27 17.83,2.27 19.78,4.22C21.73,6.17 21.73,9.34 19.78,11.29L18.29,12.78C18.3,11.96 18.17,11.14 17.89,10.36L18.36,9.88C19.54,8.71 19.54,6.81 18.36,5.64C17.19,4.46 15.29,4.46 14.12,5.64L10.59,9.17C9.41,10.34 9.41,12.24 10.59,13.41M13.41,9.17C13.8,8.78 14.44,8.78 14.83,9.17C16.78,11.12 16.78,14.29 14.83,16.24V16.24L11.29,19.78C9.34,21.73 6.17,21.73 4.22,19.78C2.27,17.83 2.27,14.66 4.22,12.71L5.71,11.22C5.7,12.04 5.83,12.86 6.11,13.65L5.64,14.12C4.46,15.29 4.46,17.19 5.64,18.36C6.81,19.54 8.71,19.54 9.88,18.36L13.41,14.83C14.59,13.66 14.59,11.76 13.41,10.59C13,10.2 13,9.56 13.41,9.17Z","magnify":"M9.5,3A6.5,6.5 0 0,1 16,9.5C16,11.11 15.41,12.59 14.44,13.73L14.71,14H15.5L20.5,19L19,20.5L14,15.5V14.71L13.73,14.44C12.59,15.41 11.11,16 9.5,16A6.5,6.5 0 0,1 3,9.5A6.5,6.5 0 0,1 9.5,3M9.5,5C7,5 5,7 5,9.5C5,12 7,14 9.5,14C12,14 14,12 14,9.5C14,7 12,5 9.5,5Z","map-marker-outline":"M12,6.5A2.5,2.5 0 0,1 14.5,9A2.5,2.5 0 0,1 12,11.5A2.5,2.5 0 0,1 9.5,9A2.5,2.5 0 0,1 12,6.5M12,2A7,7 0 0,1 19,9C19,14.25 12,22 12,22C12,22 5,14.25 5,9A7,7 0 0,1 12,2M12,4A5,5 0 0,0 7,9C7,10 7,12 12,18.71C17,12 17,10 17,9A5,5 0 0,0 12,4Z","meter-electric":"M12 2C7.04 2 3 6.04 3 11C3 14.91 5.5 18.24 9 19.47V22H11V19.94C11.33 20 11.66 20 12 20S12.67 20 13 19.94V22H15V19.47C18.5 18.23 21 14.9 21 11C21 6.04 16.96 2 12 2M14.25 14L11.25 17L9.75 15.5L11 14.25L9.75 13L12.75 10L14.25 11.5L13 12.75L14.25 14M16 9H8V7H16V9Z","minus":"M19,13H5V11H19V13Z","motion-sensor":"M10,0.2C9,0.2 8.2,1 8.2,2C8.2,3 9,3.8 10,3.8C11,3.8 11.8,3 11.8,2C11.8,1 11,0.2 10,0.2M15.67,1A7.33,7.33 0 0,0 23,8.33V7A6,6 0 0,1 17,1H15.67M18.33,1C18.33,3.58 20.42,5.67 23,5.67V4.33C21.16,4.33 19.67,2.84 19.67,1H18.33M21,1A2,2 0 0,0 23,3V1H21M7.92,4.03C7.75,4.03 7.58,4.06 7.42,4.11L2,5.8V11H3.8V7.33L5.91,6.67L2,22H3.8L6.67,13.89L9,17V22H10.8V15.59L8.31,11.05L9.04,8.18L10.12,10H15V8.2H11.38L9.38,4.87C9.08,4.37 8.54,4.03 7.92,4.03Z","home-outline":"M12 5.69L17 10.19V18H15V12H9V18H7V10.19L12 5.69M12 3L2 12H5V20H11V14H13V20H19V12H22","note-text-outline":"M15 3H5A2 2 0 0 0 3 5V19A2 2 0 0 0 5 21H19A2 2 0 0 0 21 19V9L15 3M19 19H5V5H14V10H19M17 14H7V12H17M14 17H7V15H14","open-in-new":"M14,3V5H17.59L7.76,14.83L9.17,16.24L19,6.41V10H21V3M19,19H5V5H12V3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V12H19V19Z","pencil":"M20.71,7.04C21.1,6.65 21.1,6 20.71,5.63L18.37,3.29C18,2.9 17.35,2.9 16.96,3.29L15.12,5.12L18.87,8.87M3,17.25V21H6.75L17.81,9.93L14.06,6.18L3,17.25Z","play":"M8,5.14V19.14L19,12.14L8,5.14Z","pause":"M14,19H18V5H14M6,19H10V5H6V19Z","plus":"M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z","power-plug-outline":"M16 7V3H14V7H10V3H8V7C7 7 6 8 6 9V14.5L9.5 18V21H14.5V18L18 14.5V9C18 8 17 7 16 7M16 13.67L13.09 16.59L12.67 17H11.33L10.92 16.59L8 13.67V9.09C8 9.06 8.06 9 8.09 9H15.92C15.95 9 16 9.06 16 9.09V13.67Z","power-plug":"M16,7V3H14V7H10V3H8V7H8C7,7 6,8 6,9V14.5L9.5,18V21H14.5V18L18,14.5V9C18,8 17,7 16,7Z","radiator":"M7.95,3L6.53,5.19L7.95,7.4H7.94L5.95,10.5L4.22,9.6L5.64,7.39L4.22,5.19L6.22,2.09L7.95,3M13.95,2.89L12.53,5.1L13.95,7.3L13.94,7.31L11.95,10.4L10.22,9.5L11.64,7.3L10.22,5.1L12.22,2L13.95,2.89M20,2.89L18.56,5.1L20,7.3V7.31L18,10.4L16.25,9.5L17.67,7.3L16.25,5.1L18.25,2L20,2.89M2,22V14A2,2 0 0,1 4,12H20A2,2 0 0,1 22,14V22H20V20H4V22H2M6,14A1,1 0 0,0 5,15V17A1,1 0 0,0 6,18A1,1 0 0,0 7,17V15A1,1 0 0,0 6,14M10,14A1,1 0 0,0 9,15V17A1,1 0 0,0 10,18A1,1 0 0,0 11,17V15A1,1 0 0,0 10,14M14,14A1,1 0 0,0 13,15V17A1,1 0 0,0 14,18A1,1 0 0,0 15,17V15A1,1 0 0,0 14,14M18,14A1,1 0 0,0 17,15V17A1,1 0 0,0 18,18A1,1 0 0,0 19,17V15A1,1 0 0,0 18,14Z","refresh":"M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z","robot-outline":"M17.5 15.5C17.5 16.61 16.61 17.5 15.5 17.5S13.5 16.61 13.5 15.5 14.4 13.5 15.5 13.5 17.5 14.4 17.5 15.5M8.5 13.5C7.4 13.5 6.5 14.4 6.5 15.5S7.4 17.5 8.5 17.5 10.5 16.61 10.5 15.5 9.61 13.5 8.5 13.5M23 15V18C23 18.55 22.55 19 22 19H21V20C21 21.11 20.11 22 19 22H5C3.9 22 3 21.11 3 20V19H2C1.45 19 1 18.55 1 18V15C1 14.45 1.45 14 2 14H3C3 10.13 6.13 7 10 7H11V5.73C10.4 5.39 10 4.74 10 4C10 2.9 10.9 2 12 2S14 2.9 14 4C14 4.74 13.6 5.39 13 5.73V7H14C17.87 7 21 10.13 21 14H22C22.55 14 23 14.45 23 15M21 16H19V14C19 11.24 16.76 9 14 9H10C7.24 9 5 11.24 5 14V16H3V17H5V20H19V17H21V16Z","router-wireless":"M20.2,5.9L21,5.1C19.6,3.7 17.8,3 16,3C14.2,3 12.4,3.7 11,5.1L11.8,5.9C13,4.8 14.5,4.2 16,4.2C17.5,4.2 19,4.8 20.2,5.9M19.3,6.7C18.4,5.8 17.2,5.3 16,5.3C14.8,5.3 13.6,5.8 12.7,6.7L13.5,7.5C14.2,6.8 15.1,6.5 16,6.5C16.9,6.5 17.8,6.8 18.5,7.5L19.3,6.7M19,13H17V9H15V13H5A2,2 0 0,0 3,15V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V15A2,2 0 0,0 19,13M8,18H6V16H8V18M11.5,18H9.5V16H11.5V18M15,18H13V16H15V18Z","signal":"M3,21H6V18H3M8,21H11V14H8M13,21H16V9H13M18,21H21V3H18V21Z","sitemap":"M9,2V8H11V11H5C3.89,11 3,11.89 3,13V16H1V22H7V16H5V13H11V16H9V22H15V16H13V13H19V16H17V22H23V16H21V13C21,11.89 20.11,11 19,11H13V8H15V2H9Z","smoke-detector":"M12,18A6,6 0 0,0 18,12C18,8.68 15.31,6 12,6C8.68,6 6,8.68 6,12A6,6 0 0,0 12,18M19,3A2,2 0 0,1 21,5V19A2,2 0 0,1 19,21H5C3.89,21 3,20.1 3,19V5C3,3.89 3.89,3 5,3H19M8,12A4,4 0 0,1 12,8A4,4 0 0,1 16,12A4,4 0 0,1 12,16A4,4 0 0,1 8,12Z","sort-alphabetical-ascending":"M19 17H22L18 21L14 17H17V3H19M11 13V15L7.67 19H11V21H5V19L8.33 15H5V13M9 3H7C5.9 3 5 3.9 5 5V11H7V9H9V11H11V5C11 3.9 10.11 3 9 3M9 7H7V5H9Z","swap-horizontal":"M21,9L17,5V8H10V10H17V13M7,11L3,15L7,19V16H14V14H7V11Z","thermometer":"M15 13V5A3 3 0 0 0 9 5V13A5 5 0 1 0 15 13M12 4A1 1 0 0 1 13 5V8H11V5A1 1 0 0 1 12 4Z","thermostat":"M16.95,16.95L14.83,14.83C15.55,14.1 16,13.1 16,12C16,11.26 15.79,10.57 15.43,10L17.6,7.81C18.5,9 19,10.43 19,12C19,13.93 18.22,15.68 16.95,16.95M12,5C13.57,5 15,5.5 16.19,6.4L14,8.56C13.43,8.21 12.74,8 12,8A4,4 0 0,0 8,12C8,13.1 8.45,14.1 9.17,14.83L7.05,16.95C5.78,15.68 5,13.93 5,12A7,7 0 0,1 12,5M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12C22,6.47 17.5,2 12,2Z","update":"M21,10.12H14.22L16.96,7.3C14.23,4.6 9.81,4.5 7.08,7.2C4.35,9.91 4.35,14.28 7.08,17C9.81,19.7 14.23,19.7 16.96,17C18.32,15.65 19,14.08 19,12.1H21C21,14.08 20.12,16.65 18.36,18.39C14.85,21.87 9.15,21.87 5.64,18.39C2.14,14.92 2.11,9.28 5.62,5.81C9.13,2.34 14.76,2.34 18.27,5.81L21,3V10.12M12.5,8V12.25L16,14.33L15.28,15.54L11,13V8H12.5Z","wifi-off":"M2.28,3L1,4.27L2.47,5.74C2.04,6 1.61,6.29 1.2,6.6L3,9C3.53,8.6 4.08,8.25 4.66,7.93L6.89,10.16C6.15,10.5 5.44,10.91 4.8,11.4L6.6,13.8C7.38,13.22 8.26,12.77 9.2,12.47L11.75,15C10.5,15.07 9.34,15.5 8.4,16.2L12,21L14.46,17.73L17.74,21L19,19.72M12,3C9.85,3 7.8,3.38 5.9,4.07L8.29,6.47C9.5,6.16 10.72,6 12,6C15.38,6 18.5,7.11 21,9L22.8,6.6C19.79,4.34 16.06,3 12,3M12,9C11.62,9 11.25,9 10.88,9.05L14.07,12.25C15.29,12.53 16.43,13.07 17.4,13.8L19.2,11.4C17.2,9.89 14.7,9 12,9Z","wifi":"M12,21L15.6,16.2C14.6,15.45 13.35,15 12,15C10.65,15 9.4,15.45 8.4,16.2L12,21M12,3C7.95,3 4.21,4.34 1.2,6.6L3,9C5.5,7.12 8.62,6 12,6C15.38,6 18.5,7.12 21,9L22.8,6.6C19.79,4.34 16.05,3 12,3M12,9C9.3,9 6.81,9.89 4.8,11.4L6.6,13.8C8.1,12.67 9.97,12 12,12C14.03,12 15.9,12.67 17.4,13.8L19.2,11.4C17.19,9.89 14.7,9 12,9Z","window-closed-variant":"M21 20V2H3V20H1V23H23V20M19 4V11H13V4M5 4H11V11H5M5 20V13H11V20M13 20V13H19V20Z","zigbee":"M4.06,6.15C3.97,6.17 3.88,6.22 3.8,6.28C2.66,7.9 2,9.87 2,12A10,10 0 0,0 12,22C15,22 17.68,20.68 19.5,18.6L17,18.85C14.25,19.15 11.45,19.19 8.66,18.96C7.95,18.94 7.24,18.76 6.59,18.45C5.73,18.06 5.15,17.23 5.07,16.29C5.06,16.13 5.12,16 5.23,15.87L7.42,13.6L15.03,5.7V5.6H10.84C8.57,5.64 6.31,5.82 4.06,6.15M20.17,17.5C20.26,17.47 20.35,17.44 20.43,17.39C21.42,15.83 22,14 22,12A10,10 0 0,0 12,2C9.22,2 6.7,3.13 4.89,4.97H5.17C8.28,4.57 11.43,4.47 14.56,4.65C15.5,4.64 16.45,4.82 17.33,5.17C18.25,5.53 18.89,6.38 19,7.37C19,7.53 18.93,7.7 18.82,7.82L9.71,17.19L9,17.95V18.06H13.14C15.5,18 17.84,17.81 20.17,17.5Z","account-group-outline":"M12,5A3.5,3.5 0 0,0 8.5,8.5A3.5,3.5 0 0,0 12,12A3.5,3.5 0 0,0 15.5,8.5A3.5,3.5 0 0,0 12,5M12,7A1.5,1.5 0 0,1 13.5,8.5A1.5,1.5 0 0,1 12,10A1.5,1.5 0 0,1 10.5,8.5A1.5,1.5 0 0,1 12,7M5.5,8A2.5,2.5 0 0,0 3,10.5C3,11.44 3.53,12.25 4.29,12.68C4.65,12.88 5.06,13 5.5,13C5.94,13 6.35,12.88 6.71,12.68C7.08,12.47 7.39,12.17 7.62,11.81C6.89,10.86 6.5,9.7 6.5,8.5C6.5,8.41 6.5,8.31 6.5,8.22C6.2,8.08 5.86,8 5.5,8M18.5,8C18.14,8 17.8,8.08 17.5,8.22C17.5,8.31 17.5,8.41 17.5,8.5C17.5,9.7 17.11,10.86 16.38,11.81C16.5,12 16.63,12.15 16.78,12.3C16.94,12.45 17.1,12.58 17.29,12.68C17.65,12.88 18.06,13 18.5,13C18.94,13 19.35,12.88 19.71,12.68C20.47,12.25 21,11.44 21,10.5A2.5,2.5 0 0,0 18.5,8M12,14C9.66,14 5,15.17 5,17.5V19H19V17.5C19,15.17 14.34,14 12,14M4.71,14.55C2.78,14.78 0,15.76 0,17.5V19H3V17.07C3,16.06 3.69,15.22 4.71,14.55M19.29,14.55C20.31,15.22 21,16.06 21,17.07V19H24V17.5C24,15.76 21.22,14.78 19.29,14.55M12,16C13.53,16 15.24,16.5 16.23,17H7.77C8.76,16.5 10.47,16 12,16Z","thumb-up-outline":"M5,9V21H1V9H5M9,21A2,2 0 0,1 7,19V9C7,8.45 7.22,7.95 7.59,7.59L14.17,1L15.23,2.06C15.5,2.33 15.67,2.7 15.67,3.11L15.64,3.43L14.69,8H21C22.11,8 23,8.9 23,10V12C23,12.26 22.95,12.5 22.86,12.73L19.84,19.78C19.54,20.5 18.83,21 18,21H9M9,19H18.03L21,12V10H12.21L13.34,4.68L9,9.03V19Z","thumb-down-outline":"M19,15V3H23V15H19M15,3A2,2 0 0,1 17,5V15C17,15.55 16.78,16.05 16.41,16.41L9.83,23L8.77,21.94C8.5,21.67 8.33,21.3 8.33,20.88L8.36,20.57L9.31,16H3C1.89,16 1,15.1 1,14V12C1,11.74 1.05,11.5 1.14,11.27L4.16,4.22C4.46,3.5 5.17,3 6,3H15M15,5H5.97L3,12V14H11.78L10.65,19.32L15,14.97V5Z","thumbs-up-down-outline":"M12 6C12 5.45 11.55 5 11 5H5.82L6.5 1.82L6.5 1.59C6.5 1.28 6.37 1 6.17 .79L5.38 0L.44 4.94C.17 5.21 0 5.59 0 6V12.5C0 13.33 .67 14 1.5 14H8.25C8.87 14 9.4 13.62 9.63 13.09L11.89 7.8C11.96 7.63 12 7.44 12 7.25V6M10 7.13L7.92 12H2V6.21L3.93 4.28L3.36 7H10V7.13M22.5 10H15.75C15.13 10 14.6 10.38 14.37 10.91L12.11 16.2C12.04 16.37 12 16.56 12 16.75V18C12 18.55 12.45 19 13 19H18.18L17.5 22.18L17.5 22.42C17.5 22.73 17.63 23 17.83 23.22L18.62 24L23.56 19.06C23.83 18.79 24 18.41 24 18V11.5C24 10.67 23.33 10 22.5 10M22 17.79L20.07 19.72L20.64 17H14V16.87L16.08 12H22V17.79Z","restore":"M13,3A9,9 0 0,0 4,12H1L4.89,15.89L4.96,16.03L9,12H6A7,7 0 0,1 13,5A7,7 0 0,1 20,12A7,7 0 0,1 13,19C11.07,19 9.32,18.21 8.06,16.94L6.64,18.36C8.27,20 10.5,21 13,21A9,9 0 0,0 22,12A9,9 0 0,0 13,3Z"};
  const ic = (name, cls = "") => `<svg class="mdi ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${MDI[name] || MDI["help-circle-outline"]}"/></svg>`;
  document.querySelectorAll("[data-i]").forEach((el) => { el.outerHTML = ic(el.dataset.i, el.closest(".chip") ? "s18" : ""); });
  document.getElementById("logo").innerHTML = ic("radar");
  document.getElementById("menuBtn").innerHTML = ic("dots-vertical");

  const IEEE_RE = /^0x[0-9a-f]{16}$/i;
  const STATUS = {
    active: { get label() { return t("status.active"); }, c: "var(--success)" },
    offline: { get label() { return t("status.offline"); }, c: "var(--error)" },
    offduty: { get label() { return t("status.offduty"); }, c: "var(--disabled)" },
    ghost: { get label() { return t("status.ghost"); }, c: "var(--error)" },
    removed: { get label() { return t("status.removed"); }, c: "var(--disabled)" },
    frozen: { get label() { return t("status.frozen"); }, c: "var(--disabled)" },
  };
  const KIND_ICON = { group_missed: "lightbulb-on-outline", router_missing: "router-wireless", custom_code: "webhook", reliability_goal: "heart-pulse", stand_in: "swap-horizontal", appliance_power: "power-plug", settings_drift: "tune", cold_storage: "thermometer", left_open: "door", motion_blind: "motion-sensor", odd_behaviour: "heart-pulse", sensor_disagree: "thermometer", ghost_router: "router-wireless", coordinator_hot: "thermometer", adapter_restarts: "router-wireless", adapter_dropping: "lan-disconnect", adapter_wifi: "lan-disconnect", replacement_silent: "swap-horizontal", channel_overlap: "wifi", zwave_dropped: "signal", receiver_offline: "bluetooth", receiver_full: "bluetooth", single_receiver: "bluetooth", community_avoid: "thumb-down-outline", offline: "wifi-off", silent: "wifi-off", late: "history", frozen: "thermometer", stuck_measurement: "meter-electric", impossible_reading: "alert", weak_signal: "signal", signal_drop: "signal", lqi_stuck: "signal", battery_low: "battery-alert-variant-outline", battery_soon: "battery-alert-variant-outline", update: "chip", unidentified: "help-circle-outline", replacement: "link-variant",
    flapping: "swap-horizontal", chatty: "signal", battery_drain: "battery-alert-variant-outline", binding_lost: "link-variant", binding_removed_target: "link-variant-off", broken_automation: "robot-outline", single_point: "router-wireless", router_filling: "sitemap", router_hopping: "swap-horizontal", coordinator_backup: "download", thread_split: "sitemap", thread_mesh_pieces: "lan-disconnect", thread_single_border_router: "router-wireless", z2m_memory: "chip", signal_dip: "signal", group_member_offline: "lightbulb", slow_router: "router-wireless", maintenance_due: "calendar-clock", upgrade_worse: "update", slow_commands: "history", missed_commands: "gesture-tap-button", reporting_config: "tune", naming: "pencil", stale_retained: "content-copy", retained_command: "alert", availability_mismatch: "swap-horizontal", payload_changed: "pencil", warranty_ending: "calendar-clock" };
  const EVENT_ICON = (k) => {
    if (k.startsWith("interview")) return k.endsWith("successful") ? ["check", "var(--success)"] : ["alert-circle", "var(--error)"];
    return ({ joined: ["plus", "var(--success)"], added: ["plus", "var(--success)"], rejoined: ["plus", "var(--success)"], online: ["wifi", "var(--success)"], offline: ["wifi-off", "var(--error)"],
      left: ["minus", "var(--warning)"], removed: ["delete", "var(--text-2)"], renamed: ["pencil", "var(--state-icon)"], "model changed": ["swap-horizontal", "var(--state-icon)"], moved: ["swap-horizontal", "var(--state-icon)"],
      linked: ["link-variant", "var(--state-icon)"], replaced: ["swap-horizontal", "var(--state-icon)"], "replaced by": ["swap-horizontal", "var(--text-2)"], reconfigured: ["refresh", "var(--success)"], "reconfigure failed": ["refresh", "var(--error)"], "battery replaced": ["battery-sync", "var(--success)"], "battery change suggested": ["battery-sync", "var(--info)"], "maintenance done": ["calendar-clock", "var(--success)"], "stand-in took over": ["swap-horizontal", "var(--warning)"], "back from stand-in": ["swap-horizontal", "var(--success)"], "no stand-in left": ["alert-circle", "var(--error)"], stored: ["archive-outline", "var(--text-2)"], unstored: ["archive-arrow-up-outline", "var(--success)"],
      "update available": ["chip", "var(--info)"], "adapter firmware updated": ["chip", "var(--info)"], "adapter restarted": ["refresh", "var(--warning)"], "routing scanned": ["sitemap", "var(--state-icon)"], "routes rebuilt": ["sitemap", "var(--success)"], "rebuilding routes failed": ["sitemap", "var(--error)"],
      "binding added": ["link-variant", "var(--success)"], "binding restored": ["link-variant", "var(--success)"], "binding removed": ["link-variant", "var(--error)"], unbound: ["link-variant", "var(--text-2)"], "binding asked": ["link-variant", "var(--state-icon)"], "unbind asked": ["link-variant-off", "var(--state-icon)"], "binding forgotten": ["link-variant-off", "var(--text-2)"], "binding change accepted": ["check", "var(--text-2)"],
      "payload changed": ["pencil", "var(--warning)"], "reporting changed": ["tune", "var(--success)"], "reporting change failed": ["tune", "var(--error)"], "settings changed": ["cog", "var(--state-icon)"], "install code added": ["link-variant", "var(--success)"], "touchlink reset": ["lightbulb", "var(--warning)"] })[k] || ["information-outline", "var(--text-2)"];
  };

  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  // A malformed hash (#%E0) must not stop the page from starting.
  // The address is "#<tab or device>" plus, on Devices, "?show=…&net=…&q=…" for the filters in use.
  const hashValue = () => { try { return decodeURIComponent(location.hash.slice(1).split("?")[0]); } catch (e) { return ""; } };
  const hashParams = () => new URLSearchParams(location.hash.slice(1).split("?")[1] || "");
  // Forms are filled in and read by script; pressing Enter must not submit them (no inline handlers: the CSP blocks them).
  document.addEventListener("submit", (e) => { if (e.target.method !== "dialog") e.preventDefault(); });
  const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage unavailable */ } } };
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const cap = (s) => (s ? String(s).charAt(0).toUpperCase() + String(s).slice(1) : s);
  // ------------------------------------------------------------ i18n
  // Strings live in www/i18n/<lang>.json (flat keys). t() returns plain text: use it for textContent,
  // snackbars and (wrapped in esc()) attributes. th() returns HTML: it escapes the translation and inserts
  // {vars} as given, so escape user data yourself, e.g. th("key", { name: esc(name) }).
  // A value can be {"one": "...", "other": "..."}: the form is picked with Intl.PluralRules from vars.n.
  // Missing keys fall back to English, then to the key itself (logged once).
  const I18N = { code: "en", locale: "en", pref: store.get("z2mt.lang") || "auto", auto: "en", en: {}, cur: {}, langs: [], missing: new Set() };
  const LANG_RE = /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/;
  const intl = (make) => { try { return make(I18N.locale); } catch (e) { return make("en"); } };
  let plurals = new Intl.PluralRules("en"), relFmt = new Intl.RelativeTimeFormat("en", { numeric: "always" }), listFmt = new Intl.ListFormat("en", { type: "conjunction" });
  const lookup = (key) => (Object.hasOwn(I18N.cur, key) ? I18N.cur[key] : Object.hasOwn(I18N.en, key) ? I18N.en[key] : undefined);
  const hasT = (key) => lookup(key) !== undefined;
  const pick = (v, vars) => (v && typeof v === "object" ? v[plurals.select(Number(vars?.n ?? 0))] ?? v.other ?? "" : String(v));
  // A value can end in a dot of its own ("28 дек. 2026 г."), so a full stop straight after it is left out.
  const fill = (s, vars) => (vars ? s.replace(/\{(\w+)\}(\.(?!\.))?/g, (m, k, dot = "") => {
    if (!Object.hasOwn(vars, k)) return m;
    const v = String(vars[k] ?? "");
    return v.endsWith(".") ? v : v + dot;
  }) : s);
  const missingKey = (key) => { if (!I18N.missing.has(key)) { I18N.missing.add(key); console.warn(`[z2m-tracker] missing translation: ${key}`); } return key; };
  const t = (key, vars) => { const v = lookup(key); return v === undefined ? missingKey(key) : fill(pick(v, vars), vars); };
  const th = (key, vars) => { const v = lookup(key); return v === undefined ? esc(missingKey(key)) : fill(esc(pick(v, vars)), vars); };
  // tx(): translate when the key exists, else use the server's English text (newer checks, older data).
  const tx = (key, vars, fallback) => (hasT(key) ? t(key, vars) : fallback ?? "");
  const listOf = (items) => intl(() => listFmt.format(items.map(String)));
  const haLanguage = () => {
    // The ingress iframe is same-origin with the HA frontend, so the profile language is readable from the parent.
    try { const ha = window.parent !== window ? window.parent.document.querySelector("home-assistant") : null; const l = ha?.hass?.locale?.language || ha?.hass?.language; if (l) return l; } catch (e) { /* not inside HA */ }
    try { const l = JSON.parse(localStorage.getItem("selectedLanguage") || "null"); if (l) return l; } catch (e) { /* not set */ }
    return navigator.language || "en";
  };
  const loadI18n = async () => {
    const get = async (path) => { try { const r = await fetch(path, { cache: "no-store" }); return r.ok ? await r.json() : null; } catch (e) { return null; } };
    I18N.langs = ((await get("i18n/index.json")) || {}).languages || [{ code: "en", name: "English" }];
    I18N.auto = haLanguage();
    const want = I18N.pref === "auto" ? I18N.auto : I18N.pref;
    const codes = I18N.langs.map((l) => l.code);
    const low = String(want).toLowerCase(), base = low.split("-")[0];
    const code = codes.find((c) => c.toLowerCase() === low) || codes.find((c) => c.toLowerCase() === base) || codes.find((c) => c.split("-")[0].toLowerCase() === base) || "en";
    I18N.en = (await get("i18n/en.json")) || {};
    I18N.cur = code === "en" ? I18N.en : (await get(`i18n/${code}.json`)) || {};
    I18N.code = code;
    I18N.locale = base === code.split("-")[0].toLowerCase() && LANG_RE.test(want) ? want : code;
    try { Intl.getCanonicalLocales(I18N.locale); } catch (e) { I18N.locale = code; }
    plurals = intl((l) => new Intl.PluralRules(l));
    relFmt = intl((l) => new Intl.RelativeTimeFormat(l, { numeric: "always" }));
    listFmt = intl((l) => new Intl.ListFormat(l, { type: "conjunction" }));
    document.documentElement.lang = code;
  };
  // Static markup: data-t="key" sets the text, data-ta="attr=key;attr=key" sets attributes.
  const translateStatic = (root = document) => {
    root.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
    root.querySelectorAll("[data-ta]").forEach((el) => el.dataset.ta.split(";").forEach((pair) => { const [a, k] = pair.split("="); if (a && k) el.setAttribute(a.trim(), t(k.trim())); }));
    document.title = t("app.title");
  };

  // Formatters are costly to make and a long list asks for one per row: one of each per language.
  const FMT = { locale: null, made: {} };
  const fmtr = (key, make) => { if (FMT.locale !== I18N.locale) { FMT.locale = I18N.locale; FMT.made = {}; } return (FMT.made[key] ||= intl(make)); };
  const fmtDate = (iso, time = true) => { if (!iso) return ""; const d = new Date(typeof iso === "number" ? iso * 1000 : iso); return isNaN(d) ? "" : (time ? fmtr("dt", (l) => new Intl.DateTimeFormat(l, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })) : fmtr("d", (l) => new Intl.DateTimeFormat(l, { day: "numeric", month: "short", year: "numeric" }))).format(d); };
  const fmtTime = (iso) => intl((l) => new Date(iso).toLocaleTimeString(l, { hour: "2-digit", minute: "2-digit" }));
  const ago = (iso) => { if (!iso) return null; const t = new Date(iso).getTime(); return isNaN(t) ? null : (Date.now() - t) / 1000; };
  // A length of time with its minutes, for one that is used up bit by bit: "2 h 10 min", "5 days 4 h".
  const spanExact = (s) => { const m = Math.floor(s / 60), h = Math.floor(m / 60), d = Math.floor(h / 24); return d >= 4 ? [t("unit.days", { n: d }), h % 24 ? t("unit.hours", { n: h % 24 }) : ""].filter(Boolean).join(" ") : h ? [t("unit.hours", { n: h }), m % 60 ? t("unit.minutes", { n: m % 60 }) : ""].filter(Boolean).join(" ") : t("unit.minutes", { n: m }); };
  const span = (s) => (s < 90 ? t("unit.seconds", { n: Math.max(1, Math.round(s)) }) : s < 3600 ? t("unit.minutes", { n: Math.max(1, Math.round(s / 60)) }) : s < 172800 ? t("unit.hours", { n: Math.round(s / 3600) }) : t("unit.days", { n: Math.round(s / 86400) }));
  const unit = (n, word) => relFmt.format(-n, word);
  // inline: for use mid-sentence ("Last seen just now"); Intl output is already lower case where the language wants it.
  const relTime = (iso, inline = false) => { const s = ago(iso); if (s === null) return t(inline ? "time.never_inline" : "time.never"); if (s < 60) return t(inline ? "time.just_now_inline" : "time.just_now"); if (s < 3600) return unit(Math.round(s / 60), "minute"); if (s < 172800) return unit(Math.round(s / 3600), "hour"); if (s < 5184000) return unit(Math.round(s / 86400), "day"); if (s < 63072000) return unit(Math.round(s / 2592000), "month"); return unit(Math.round(s / 31536000), "year"); };
  const todayIso = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; };
  // Networks behind another maker's hub, read from Home Assistant (hub_devices.py): no signal and no map.
  // The time they have is when a value last changed, not when the device was heard.
  const HUBS = { hue: "Philips Hue", deconz: "deCONZ" };
  // The networks that are not a Zigbee2MQTT base topic.
  const OTHER_NETS = ["zha", "matter", "wifi", "zwave", "bluetooth", ...Object.keys(HUBS), "picked"];
  const netLabel = (bt) => (!bt || bt === "unknown" ? t("common.unknown") : bt === "zha" ? "ZHA" : bt === "matter" ? "Matter" : bt === "wifi" ? "Wi-Fi" : bt === "zwave" ? "Z-Wave" : bt === "bluetooth" ? "Bluetooth" : HUBS[bt] ? HUBS[bt] : bt === "picked" ? t("net.picked") : bt === "zigbee2mqtt" ? t("net.main") : cap(bt.replace(/^zigbee2mqtt[_-]?/, "").replace(/[_-]/g, " ").trim()) || bt);
  const nameOf = (d) => {
    if (!d) return null;
    if (d.friendly_name && !IEEE_RE.test(d.friendly_name)) return d.friendly_name;
    const n = (d.names || []).filter((x) => x.name && !IEEE_RE.test(x.name));
    if (n.length) return n[n.length - 1].name;
    return d.ha_name && !IEEE_RE.test(d.ha_name) ? d.ha_name : null;
  };
  const formerOf = (d) => { const c = nameOf(d); return [...new Set((d.names || []).map((n) => n.name).filter((n) => n && n !== c && !IEEE_RE.test(n)))]; };
  // Frozen: from a network the app no longer listens to (the other Zigbee stack, or a removed base topic).
  const restartBtn = (net) => `<button class="btn" data-act="za-restart" data-net="${esc(net)}">${ic("refresh", "s18")}${th("zadmin.restart")}</button>`;
  const forgetAct = () => `<div class="alert-acts"><button class="btn danger" data-act="forget">${ic("delete", "s18")}${th("forget.ok")}</button></div>`;
  const statusOf = (d) => (d.status === "removed" ? "removed" : d.frozen ? "frozen" : d.type !== "Coordinator" && d.interview_state && d.interview_state !== "SUCCESSFUL" ? "ghost" : d.availability === "offline" ? (d.off_duty ? "offduty" : "offline") : "active");
  // The checks ignored on a device: {kind: until, or null for good}. One whose time has passed counts again.
  const ignoredKinds = (d) => Object.entries(d.muted || {}).filter(([, until]) => !until || new Date(until) > Date.now()).map(([kind]) => kind);
  const warnings = (d) => (d.issues || []).filter((i) => i.severity === "warning");
  // Warnings that mean the device has stopped working (or is about to) show red, the rest amber.
  const SEVERE_KINDS = new Set(["offline", "silent", "unidentified", "network_offline"]);
  const severe = (i, d = state.byIeee.get(i.ieee)) => SEVERE_KINDS.has(i.kind) || (i.kind === "battery_low" && typeof d?.battery === "number" && d.battery <= 5);
  const topWarning = (d) => { const w = warnings(d); return w.find((i) => severe(i, d)) || w[0]; };
  const critTag = () => `<span class="pill">${ic("alert")}${th("critical.tag")}</span>`;
  // Stored: put away for part of the year (Christmas lights). No checks run on it until it comes back.
  const storeTag = () => `<span class="pill">${ic("archive-outline")}${th("storage.tag")}</span>`;
  // Off on purpose, as the Off Duty integration says. Offline then isn't a problem, and no check runs.
  const dutyNote = (d) => d.off_duty && d.status !== "removed" ? `<div class="alert" style="--a:var(--text-2)">${ic("pause")}<div class="body"><b>${th("offduty.title")}</b> ${th("offduty.since", { date: esc(fmtDate(d.off_duty.since)) })}${d.off_duty.reason ? ` ${esc(d.off_duty.reason)}.` : ""} ${th("offduty.text")}</div></div>` : "";
  // Carried about in a walk test (walk.js): its offline and silent alerts wait, unless it is critical.
  const walkNote = (d) => (state.data.walk?.ieee !== d.ieee ? "" : `<div class="alert" style="--a:var(--info)">${ic("signal")}<div class="body"><b>${th("walk.title")}:</b> ${th(d.critical ? "walk.critical" : "walk.note")}</div><button class="btn" data-act="walk-open">${th("walk.open")}</button></div>`);
  // "Can I do without this router?" (removal.js): Zigbee routers only. The note says a test runs, or how the last one ended.
  const canUnplug = (d) => Boolean(d) && d.type === "Router" && d.status === "active" && !d.frozen && !d.stored && !d.off_duty && d.instance !== "matter" && !dbmNet(d) && !state.data.demo;
  const removalBtn = (d, cls = "btn", label = "removal.button") => `<button class="${cls}" data-act="removal-open" data-ieee="${esc(d.ieee)}">${ic("power-plug-outline", "s18")}${th(label)}</button>`;
  // A picked device: why it counts as offline when Home Assistant doesn't say so itself, and a second source for it.
  const pickedNote = (d) => {
    const p = d.picked;
    if (!p || d.status === "removed") return "";
    const note = (tone, icon, html) => `<div class="alert" style="--a:var(--${tone})">${ic(icon)}<div class="body">${html}</div></div>`;
    return (p.covered ? note("warning", "alert", th("picks.covered_note", { source: esc(p.covered) })) : "")
      + (p.why === "no_change" ? note("info", "information-outline", th("picks.why.no_change", { n: esc(p.every) })) : "");
  };
  const removalNote = (d, named = false) => {
    if (!canUnplug(d)) return "";
    const r = state.data.removal, run = r?.running[d.instance], mine = run?.ieee === d.ieee, last = r?.last[d.ieee];
    if (!mine && !last) return "";
    const text = mine ? th(run.ends ? "removal.note_running" : "removal.note_waiting", { ends: esc(fmtDate(run.ends)) }) : th("removal.note_last", { date: esc(fmtDate(last.at, false)), result: th(`removal.short.${last.verdict}`) });
    return `<div class="alert" style="--a:${mine ? "var(--info)" : "var(--text-2)"}">${ic("power-plug-outline")}<div class="body"><b>${named ? `${esc(nameOf(d))}: ` : ""}${th("removal.note")}</b> ${text}</div>${removalBtn(d, "btn", "removal.show")}</div>`;
  };
  // Moving between ZHA and Zigbee2MQTT (migration.js): the note on a device that is in the plan and not finished.
  const migrationNote = (d) => {
    const m = state.data.migration, at = m?.devices[d.ieee];
    if (!at || at === "done" || at === "skipped") return "";
    return `<div class="alert" style="--a:var(--info)">${ic("swap-horizontal")}<div class="body"><b>${th("migration.note")}</b> ${th(m.paused ? "migration.paused" : `migration.s.${at}`, { from: esc(netLabel(m.from)), to: esc(netLabel(m.to)) })}</div><button class="btn" data-act="migration-open">${th("migration.show")}</button></div>`;
  };
  // A new channel (Network > Radio) or coordinator (Network > Coordinator), step by step (netchange.js): the button, and what is followed now.
  const netChangeRow = (net, kind) => {
    if (state.data.demo) return "";
    const run = state.data.network_change?.running[net], mine = run?.kind === kind;
    const text = mine ? th(run.at ? "netchange.row_running" : "netchange.row_waiting") : th(`netchange.row_${kind}`, { net: esc(netLabel(net)) });
    return `<div class="zha-note"><span class="muted">${text}</span><button class="btn" data-act="netchange-open" data-net="${esc(net)}" data-kind="${kind}">${ic("swap-horizontal", "s18")}${th(mine ? "removal.show" : `netchange.button.${kind}`)}</button></div>`;
  };
  const storeRow = (d) => d.status !== "removed" && d.type !== "Coordinator" ? `<div class="set-row"><div class="text"><div class="t1">${th("storage.device")}</div><div class="t2">${d.stored ? th("storage.device_since", { date: esc(fmtDate(d.stored.since, false)) }) : th("storage.device_desc")}</div></div>
        <label class="switch"><input type="checkbox" id="storeSw" data-ieee="${esc(d.ieee)}" ${d.stored ? "checked" : ""} aria-label="${esc(t("storage.device"))}"><span class="track"></span><span class="thumb"></span></label></div>` : "";
  const vendorOf = (d) => d.vendor || (/^_T[ZY]/.test(d.manufacturer || "") ? "Tuya" : d.manufacturer);
  const deviceLine = (d) => [vendorOf(d), d.model || d.model_id].filter(Boolean).join(" ");
  const powerOf = (d) => { const p = (d.power_source || "").toLowerCase(); if (p.includes("mains")) return t("power.mains"); if (p.includes("dc")) return t("power.dc"); if (!p.includes("battery") && d.type === "Router") return t("power.mains"); return null; };
  const typeLabel = (type) => (type ? tx(`type.${type}`, null, type) : null);
  const lqiOf = (d) => (d.status === "removed" ? null : d.metrics?.lqi_24h ?? d.lqi ?? null);
  const sigBars = (q) => {
    const n = q >= 150 ? 4 : q >= 100 ? 3 : q >= 50 ? 2 : q > 0 ? 1 : 0;
    const c = n >= 3 ? "var(--success)" : n === 2 ? "var(--warning)" : "var(--error)";
    const label = t(n >= 3 ? "signal.strong" : n === 2 ? "signal.fair" : "signal.weak");
    return `<span class="sig" role="img" style="--c:${c}" title="${esc(t("signal.title", { label, lqi: Math.round(q) }))}" aria-label="${esc(t("signal.aria", { label, lqi: Math.round(q) }))}">${[1, 2, 3, 4].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
  };
  // Wi-Fi signal in dBm as the same four bars: -55 or better 4, -67 3, -75 2, weaker 1.
  // Z-Wave's sub-GHz radio works at lower levels than Wi-Fi: its weak-signal check starts at -85 dBm.
  const ZWAVE_DBM = [-65, -75, -85];
  // Bluetooth works at lower levels still: its weak-signal check starts at -90 dBm.
  const BT_DBM = [-65, -75, -90];
  const dbmCut = (d) => (d?.instance === "zwave" ? ZWAVE_DBM : d?.instance === "bluetooth" ? BT_DBM : undefined);
  const dbmBars = (dbm, cut = [-55, -67, -75]) => {
    const n = dbm >= cut[0] ? 4 : dbm >= cut[1] ? 3 : dbm >= cut[2] ? 2 : 1;
    const c = n >= 3 ? "var(--success)" : n === 2 ? "var(--warning)" : "var(--error)";
    const label = t("wifi.signal_title", { label: t(n >= 3 ? "signal.strong" : n === 2 ? "signal.fair" : "signal.weak"), dbm: Math.round(dbm) });
    return `<span class="sig" role="img" style="--c:${c}" title="${esc(label)}" aria-label="${esc(label)}">${[1, 2, 3, 4].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
  };
  const rssiOf = (d) => (d.status === "removed" ? null : d.rssi_summary?.avg_24h ?? d.rssi ?? null);
  const isWifi = (d) => d?.protocol === "wifi";
  const isZwave = (d) => d?.protocol === "zwave";
  // Only a node that can sleep is ever asleep or awake. Its firmware update starts when it wakes up.
  const zwSleeps = (d) => isZwave(d) && ["asleep", "awake"].includes(d.zwave?.status);
  const zwWaits = (d) => zwSleeps(d) && d.update?.state === "updating" && !d.update.progress;
  const isBt = (d) => d?.protocol === "bluetooth";
  // Behind a hub, or picked from Home Assistant (picked.py): both have no signal, and a last change instead of a last message.
  const isHub = (d) => Boolean(HUBS[d?.protocol]) || d?.protocol === "picked";
  const isPicked = (d) => d?.protocol === "picked";
  const quietNet = (net) => isHub({ protocol: net });
  // Networks without link quality (their signal is in dBm, or there is none), and whose devices have no Zigbee type or interview.
  const dbmNet = (d) => isWifi(d) || isZwave(d) || isBt(d) || isHub(d);
  const seenLabel = (d, key) => th(isHub(d) ? "hub.last_changed" : key);
  const seenAgo = (d) => (d.last_seen ? relTime(d.last_seen) : t(isHub(d) ? "hub.no_change" : "time.never"));
  const WIFI_EXTRAS = ["esphome", "shelly", "wled"];
  // The protocol chip and filter only show once more than one protocol is in use.
  const multiProto = () => (state.data?.protocols || []).length > 1;
  const protoLabel = (p) => t(`devices.protocol.${p}`);
  const protoChip = (d) => (multiProto() && d.protocol ? ` <span class="pill proto">${esc(protoLabel(d.protocol))}</span>` : "");
  const sigCell = (d) => (dbmNet(d) ? (rssiOf(d) == null ? null : dbmBars(rssiOf(d), dbmCut(d))) : lqiOf(d) == null ? null : sigBars(lqiOf(d)));
  const noSignalHint = (d) => (d.integration === "esphome" ? th("wifi.turn_on_esphome", { sensor: "<code>wifi_signal</code>" }) : d.integration === "shelly" ? th("wifi.turn_on_shelly") : d.integration === "wled" ? th("wifi.turn_on_wled") : th("wifi.no_signal"));
  const batColor = (v, low = 15) => (v === null || v === undefined ? "var(--text-2)" : v <= low ? "var(--error)" : v <= low + 20 ? "var(--warning)" : "var(--success)");
  const batLow = (d) => d.limits?.battery_percent ?? state.data?.options?.battery_alert_percent ?? 15;
  const kindIcon = (d) => {
    const t = `${d.description || ""} ${d.model || ""}`.toLowerCase();
    const map = [["smoke", "smoke-detector"], ["radiator", "radiator"], ["thermostat", "thermostat"], ["receiver", "thermostat"], ["bulb", "lightbulb"], ["plug", "power-plug"], ["socket", "power-plug"],
      ["mini switch", "gesture-tap-button"], ["push button", "gesture-tap-button"], ["switch", "light-switch"], ["dimmer", "light-switch"], ["door", "door"], ["window", "window-closed-variant"], ["contact", "door"],
      ["motion", "motion-sensor"], ["presence", "motion-sensor"], ["temperature", "thermometer"], ["humidity", "thermometer"], ["air quality", "thermometer"], ["meter", "meter-electric"], ["repeater", "router-wireless"]];
    const hit = map.find(([w]) => t.includes(w));
    return hit ? hit[1] : d.instance === "wifi" ? "wifi" : d.instance === "zwave" ? "router-wireless" : d.instance === "bluetooth" ? "bluetooth" : isHub(d) && /\b(lamp|light|spot|bulb|candle|filament|lightstrip)\b/.test(t) ? "lightbulb" : isPicked(d) ? "home-assistant" : d.type === "Router" ? "router-wireless" : "zigbee";
  };
  const stateIc = (d, cls = "") => {
    const st = statusOf(d);
    const w = topWarning(d);
    const tone = st === "removed" || st === "frozen" || st === "offduty" ? "off" : st !== "active" ? "bad" : w ? (severe(w, d) ? "bad" : "warn") : "";
    return `<span class="state-ic ${tone} ${cls}">${ic(kindIcon(d))}</span>`;
  };
  // Search text: names, vendor + model (as shown in the list and the models card), type and the kind of device (bulb, plug, door...).
  // The text a search looks through, built once per device and load (and again after a language change).
  const HAY = new WeakMap();
  const haystack = (d) => { const c = HAY.get(d); if (c && c.l === I18N.locale) return c.h; const h = haystackOf(d); HAY.set(d, { l: I18N.locale, h }); return h; };
  const haystackOf = (d) => [d.ieee, nameOf(d), d.friendly_name, ...(d.names || []).map((n) => n.name), deviceLine(d), d.model, vendorOf(d), d.vendor, d.description, d.model_id, d.manufacturer, d.oui_vendor, d.z2m_description, d.ha_name, d.area, d.note, d.instance, netLabel(d.instance), d.type, typeLabel(d.type), kindIcon(d).replace(/-/g, " "), ...Object.values(d.asset || {})].filter(Boolean).join(" ").toLowerCase();
  const queryTerms = () => state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matchesQuery = (terms) => (d) => { if (!terms.length) return true; const h = haystack(d); return terms.every((x) => h.includes(x)); };

  // ------------------------------------------------------------ server-made text
  // The app sends English text (also used for HA notifications) plus msg + params. These translate it
  // when the language has the key, and fall back to the English text for anything newer or older.
  const readingName = (k) => tx(`reading.${k}`, null, cap(String(k).replace(/_/g, " ")));
  // -12 °C (10 °F): sensors send °C, and the app doesn't know which one the home uses.
  const degBoth = (v) => (typeof v === "number" ? `${num1(v)} °C (${Math.round(v * 1.8 + 32)} °F)` : "");
  const coldVars = (p) => { p.value = degBoth(p.value); p.limit = degBoth(p.limit); p.normal = degBoth(p.normal); };
  const coldRise = (p) => { p.rise = `${num1(p.rise)} °C (${num1(p.rise * 1.8)} °F)`; };
  const APPLIANCES = ["fridge", "freezer", "washing_machine", "dishwasher", "dryer", "pump", "heater", "always_on", "other"];
  const num2 = (n) => fmtr("n2", (l) => new Intl.NumberFormat(l, { maximumFractionDigits: 2 })).format(n);
  // The user's own name for the appliance, else what kind it is.
  const appVars = (p) => {
    p.what = p.label || t(`appliance.kind_${p.kind}`);
    if (p.usual !== undefined) p.usual = span(p.usual);
    for (const k of ["value", "normal"]) if (typeof p[k] === "number") p[k] = num2(p[k]);
  };
  const ISSUE_VARS = {
    appliance_nonstop: appVars, appliance_stopped: appVars, appliance_stopped_always: appVars, appliance_high: appVars, appliance_high_level: appVars, appliance_high_runs: appVars,
    cold_limit_freezer: coldVars, cold_limit_fridge: coldVars, cold_warm_freezer: coldVars, cold_warm_fridge: coldVars, cold_creep_freezer: coldRise, cold_creep_fridge: coldRise,
    flapping: (p) => { p.what = listOf([p.outages ? t("issue.flapping.outages", { n: p.outages }) : null, p.leaves ? t("issue.flapping.leaves", { n: p.leaves }) : null].filter(Boolean)); },
    ghost_router: (p) => { p.removed = fmtDate(p.removed, false); },
    single_point: (p) => { p.extra = p.devices ? t("issue.single_point.extra", { n: p.devices }) : ""; },
    receiver_offline: (p) => { p.only = p.n ? t("issue.receiver_offline.only", { n: p.n, names: listOf(p.names || []) }) : ""; },
    reliability_goal: (p) => { p.left = spanExact(p.left); p.goal = num2(p.goal); },
    reliability_goal_missed: (p) => { p.goal = num2(p.goal); },
    late: (p) => { p.every = span(p.every); },
    late_learned: (p) => { p.every = span(p.every); p.longest = span(p.longest); },
    late_model: (p) => { p.every = span(p.every); },
    late_together: (p) => { p.names = listOf([...(p.names || []), ...(p.more ? [t("issue.router_offline.more", { n: p.more })] : [])]); },
    left_open: (p) => { p.usual = span(p.usual); },
    left_open_part: (p) => { p.usual = span(p.usual); },
    lqi_stuck: (p) => { p.seconds = span(p.seconds); },
    sensor_disagree: (p) => { p.gap = num1(p.gap); },
    sensor_disagree_humidity: (p) => { p.gap = num1(p.gap); },
    stuck_measurement: (p) => { p.seconds = span(p.seconds); },
    stuck_measurement_on: (p) => { p.seconds = span(p.seconds); },
    stuck_measurement_ha: (p) => { p.seconds = span(p.seconds); },
    stuck_measurement_on_ha: (p) => { p.seconds = span(p.seconds); },
    impossible_reading: (p) => { p.value = num1(p.value); p.lo = num1(p.lo); p.hi = num1(p.hi); p.unit = p.unit === "%" ? "%" : ` ${p.unit}`; },
    impossible_reading_no_range: (p) => { p.value = num1(p.value); p.unit = p.unit === "%" ? "%" : ` ${p.unit}`; },
    impossible_battery: (p) => { p.value = num1(p.value); },
    humidity_stuck: (p) => { p.cause = t(p.value === 100 ? "issue.humidity_stuck.cause_wet" : "issue.humidity_stuck.cause_dry"); p.value = num1(p.value); },
    odd_messages: (p) => { p.factor = p.factor >= 10 ? Math.round(p.factor) : num1(p.factor); p.seconds = span(p.seconds); },
    odd_battery: (p) => { p.factor = p.factor >= 10 ? Math.round(p.factor) : num1(p.factor); p.usual = num1(p.usual); p.dropped = num1(p.dropped); },
    battery_drain_cold: (p) => { p.temp = num1(p.temp); },
    battery_drain_cold_via: (p) => { p.temp = num1(p.temp); },
    odd_signal: (p) => { p.seconds = span(p.seconds); },
    payload_changed: (p) => { p.lead = p.firmware ? t("issue.payload_changed.since", { version: p.firmware }) : ""; p.what = listOf([t("issue.payload_changed.gone", { keys: p.gone }), p.new ? t("issue.payload_changed.new", { keys: p.new }) : null].filter(Boolean)); },
    router_offline: (p) => { p.names = listOf([...(p.names || []), ...(p.more ? [t("issue.router_offline.more", { n: p.more })] : [])]); },
    power_loss: (p) => { p.names = listOf([...(p.names || []), ...(p.more ? [t("issue.router_offline.more", { n: p.more })] : [])]); },
    router_hopping: (p) => { p.quality = p.lqi_min === null || p.lqi_min === undefined ? "" : p.lqi_min === p.lqi_max ? t("issue.router_hopping.lqi", { lqi: p.lqi_min }) : t("issue.router_hopping.lqi_range", { min: p.lqi_min, max: p.lqi_max }); },
    pairing_open: (p) => {
      const parts = [p.origin === "frontend" || p.origin === "mqtt" ? t(`issue.pairing_open.${p.origin}`) : null, p.device ? t("issue.pairing_open.device", { device: p.device }) : null, p.left != null ? t("issue.pairing_open.left", { duration: span(p.left) }) : null];
      p.extra = parts.filter(Boolean).map((x) => ` · ${x}`).join("");
    },
    warranty_ending: (p) => { p.date = mtDate(p.date); },
    warranty_ending_today: (p) => { p.date = mtDate(p.date); },
    signal_dip: (p) => { p.period = tx(`issue.signal_dip.${p.period}`, null, p.period); },
    upgrade_worse: (p) => {
      p.date = fmtDate(p.at, false);
      p.what = listOf((p.changes || []).map((c) => t(c.what === "firmware" ? "upgrade.short_firmware" : "upgrade.short_z2m", { version: c.to })));
      p.list = listOf((p.metrics || []).map((m) => t("upgrade.issue_metric", { metric: t(`upgrade.metric.${m.key}`), before: upgNum(m.key, m.before), after: upgNum(m.key, m.after) })));
    },
    router_missing: (p) => { p.names = listOf(p.names || []); },
    group_missed: (p) => { p.names = listOf(p.names || []); },
    custom_code: (p) => { p.date = fmtDate(p.at, false); p.names = listOf(p.names || []); },
    naming_ieee: (p) => { p.extra = p.suggested ? t("issue.naming.suggested", { name: p.suggested }) : ""; },
    naming_pattern: (p) => { p.extra = p.suggested ? t("issue.naming.suggested", { name: p.suggested }) : ""; },
  };
  // Likely causes of a daily signal dip (dip_cause.py), most likely first: translated lines, English as the fallback.
  const dipCauses = (i) => (i.causes || []).map((c) => tx(`dip.cause.${c.msg}`, c.params, c.text)).filter(Boolean);
  // Devices behind an offline router, folded into a power loss or gone quiet together are shown inside the lead issue, not on their own.
  const nestedIssue = (i, keys) => Boolean(i.behind) && keys.has(`${i.kind}:${i.behind}`);
  const ownIssues = (issues) => { const keys = new Set(issues.map((i) => i.key)); return issues.filter((i) => !nestedIssue(i, keys)); };
  const healthIssues = (issues) => ownIssues(issues).filter((i) => i.kind !== "update");
  // Health lists one row per device: its worst issue leads and the rest fold under it. Network and group issues stay one row each.
  const issueRank = (i) => (i.severity !== "warning" ? 3 : SEVERE_KINDS.has(i.kind) ? 0 : severe(i) ? 1 : 2);
  const healthRows = (issues) => {
    const rows = [], byDev = new Map();
    for (const i of healthIssues(issues)) {
      if (isNetIssue(i)) { rows.push([i]); continue; }
      if (!byDev.has(i.ieee)) { byDev.set(i.ieee, []); rows.push(byDev.get(i.ieee)); }
      byDev.get(i.ieee).push(i);
    }
    rows.forEach((g) => g.sort((a, b) => issueRank(a) - issueRank(b)));
    return rows;
  };
  const issueVars = (i) => {
    const p = { ...(i.params || {}) };
    if (p.seconds !== undefined) p.duration = span(p.seconds);
    if (p.since) p.since = fmtDate(p.since);
    if (p.reading) p.reading = readingName(p.reading);
    ISSUE_VARS[i.msg]?.(p);
    return p;
  };
  // −1.4 and +1.4: a calibration value with its sign, a real minus.
  const signedNum = (n) => `${n < 0 ? "−" : "+"}${num1(Math.abs(n))}`;
  const issueLabel = (i) => tx(`issue.label.${i.kind}`, null, i.label);

  // ------------------------------------------------------------ naming pattern
  // Same rules as naming.py (render/_tidy/_value): keep the two in step.
  const tidyName = (v) => String(v ?? "").split(/\s+/).join(" ").trim().replace(/([-_·,:|])(\s*[-_·,:|])+/g, "$1").replace(/^[\s\-_·,:|/]+|[\s\-_·,:|/]+$/g, "").split(/\s+/).join(" ").trim().replace(/\s+([,:;.])/g, "$1");
  const nameValue = (v) => tidyName(String(v ?? "").replace(/\//g, "-").replace(/[+#]/g, ""));
  const renderPattern = (pattern, vals, taken) => {
    if (!pattern) return null;
    const base = pattern.replace(/\{([a-z]+)\}/g, (m, k) => (k === "n" ? "\0" : vals[k] || ""));
    if (!tidyName(base.replace(/\0/g, ""))) return null;
    const hasN = base.includes("\0");
    for (let n = 1; n < 1000; n++) {
      const name = (hasN ? tidyName(base.replace(/\0/g, String(n))) : n === 1 ? tidyName(base) : `${tidyName(base)} ${n}`).slice(0, 120).trimEnd();
      if (!taken.has(name.toLowerCase())) return name;
    }
    return null;
  };
  // Names in use on active devices, lower case, leaving out the given device.
  const takenNames = (except) => new Set((state.data?.devices || []).filter((d) => d.status === "active" && d.type !== "Coordinator" && d.friendly_name && d.ieee !== except).map((d) => d.friendly_name.toLowerCase()));
  const NAME_TOKENS_HTML = Object.fromEntries(["area", "type", "model", "n"].map((k) => [k, `<span translate="no" class="mono">{${k}}</span>`]));
  // Naming issues with a suggested name: what Rename to pattern offers.
  const namingRenames = () => (state.data?.issues || []).filter((i) => { const d = state.byIeee.get(i.ieee); return i.kind === "naming" && i.params?.suggested && d?.status === "active" && (!viaHa(d) || d.zha_tools); });
  const namingOk = () => { const n = document.querySelectorAll('#cText input[name="nm"]:checked').length; $("#cOk").textContent = t("naming.rename_n", { n }); $("#cOk").disabled = !n; };
  const namingExample = (pattern) => (pattern ? renderPattern(pattern, { area: t("settings.naming_sample_area"), type: "Motion", model: "RTCGQ11LM" }, new Set()) || t("settings.naming_example_none") : t("settings.naming_off"));
  // Simple mode: a plain-words variant ("issue.<msg>.title.simple") when this language has one, else the usual text.
  const issueText = (i, part) => {
    if (!i.msg) return i[part];
    const key = `issue.${i.msg}.${part}`, vars = issueVars(i);
    return isSimple() && Object.hasOwn(I18N.cur, `${key}.simple`) ? t(`${key}.simple`, vars) : tx(key, vars, i[part]);
  };
  const issueTitle = (i) => issueText(i, "title");
  const issueDetail = (i) => issueText(i, "detail");
  const isNetIssue = (i) => /^(network|group):/.test(String(i.ieee));
  const groupName = (name, bt) => (state.data.instances.length > 1 ? `${name} (${netLabel(bt)})` : name);
  // "All devices" and "Critical devices" in the page's language; every other goal has its group's own name.
  const goalName = (kind, name) => (["all", "critical"].includes(kind) ? t(`goals.kind.${kind}`) : name);
  const issueName = (i) => (String(i.ieee).startsWith("network:") && i.instance ? t("net.network", { name: netLabel(i.instance) }) : String(i.ieee).startsWith("group:") && i.instance ? groupName(i.name, i.instance) : i.kind === "reliability_goal" ? goalName(i.params?.group, i.name) : i.name);
  const findingText = (f) => {
    if (!f.msg) return f.text;
    const p = { ...(f.params || {}) };
    if (p.net) p.net = netLabel(p.net);
    if (p.nets) p.nets = listOf(p.nets.map(netLabel));
    return tx(`radio.finding.${f.msg}`, p, f.text);
  };
  const checkLabel = (c) => tx(`check.${c.key}.label`, null, c.label);
  // A check whose description names Zigbee2MQTT has a second one for ZHA (check.<key>.description_zha).
  const checkDesc = (c) => { const d = tx(`check.${c.key}.description`, null, c.description); return isZha() ? tx(`check.${c.key}.description_zha`, null, d) : d; };
  // Event kinds and the fixed English details the app writes (stored in history, so matched by text).
  // A network event is named after the network ("Main network online"), so its kind drops the word "network".
  const netKind = (e) => (e.ieee === "network" ? String(e.kind || "").replace(/^network /, "") : e.kind);
  const eventKind = (k) => tx(`event.kind.${String(k).replace(/[^a-z0-9]+/gi, "_").toLowerCase()}`, null, k);
  const EVENT_DETAILS = [
    [/^Appeared in the Z2M device list$/, "appeared"], [/^Back in the Z2M device list$/, "back"], [/^Gone from the Z2M device list$/, "gone"],
    [/^Device left the network$/, "left"], [/^Zigbee2MQTT stopped \(coordinator or service offline\)$/, "z2m_stopped"], [/^Zigbee2MQTT is running again$/, "z2m_running"],
    [/^From (.+)$/, "moved_from", ["from"]], [/^Now on (.+)$/, "now_on", ["version"]], [/^Was up (\d+) h$/, "was_up", ["n"]], [/^Was up (\d+) min$/, "was_up_min", ["n"]],
    [/^(\d+) nodes, (\d+) links$/, "scan", ["nodes", "links"]], [/^(\d+) lost binding\(s\) dismissed$/, "bindings_dismissed", ["n"]],
    [/^Rejoined while pairing was open only through (.+)$/, "repaired", ["via"]], [/^Replaces (.+)$/, "replaces", ["name"]], [/^Replaced by (.+)$/, "replaced_by", ["name"]], [/^Ends in (.{1,4})$/, "ends_in", ["tail"]],
  ];
  const eventDetail = (e) => {
    const d = e.detail || "";
    for (const [re, key, names = []] of EVENT_DETAILS) {
      const m = d.match(re);
      if (m) return tx(`event.detail.${key}`, Object.fromEntries(names.map((n, i) => [n, n === "n" ? Number(m[i + 1]) : m[i + 1]])), d);
    }
    return d;
  };

  const api = async (path, body) => {
    // A stored copy is on screen (offline.js): a change made from it would act on a state nobody has checked.
    if (body !== undefined && state.stale) { const msg = t("offline.blocked"); snack(msg, 4000); throw new Error(msg); }
    const opts = body === undefined ? { cache: "no-store" } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(path, opts);
    let data = null; try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) throw new Error((data && (data.error || (data.errors && Object.values(data.errors).join(", ")))) || ([502, 503, 504].includes(r.status) ? t("app.not_answering") : `HTTP ${r.status}`));
    if (body !== undefined) offlineTouched(path);
    return data;
  };

  const state = {
    data: null, byIeee: new Map(), view: "health", chip: store.get("z2mt.chip") || "all", proto: store.get("z2mt.proto") || "all", query: "",
    // Open sub-tab of each section with sub-tabs (Network, Upkeep).
    sub: { network: "map", upkeep: "batteries" },
    sort: store.get("z2mt.sort") || "status", dir: Number(store.get("z2mt.dir")) || 0,
    open: null, moreTab: "info", settings: null, version: null, editing: false,
    // Device details: "page" (its own full-width page, the default), "pane" (beside the list) or "dialog".
    layout: ["dialog", "pane"].includes(store.get("z2mt.layout")) ? store.get("z2mt.layout") : "page",
    // Network picked on the Network tab when more than one Zigbee2MQTT is tracked: "all" or a base topic.
    net: store.get("z2mt.net") || null,
    group: store.get("z2mt.group") === "1", areas: null, pairNet: null, pairForm: {}, openGroups: new Set(), ibAll: new Set(), setQuery: "", setSec: null, tempPick: null, openCoords: new Set(), openGroupHist: new Set(), usedOpen: new Set(), openScores: new Set(), openApps: new Set(), openGrps: new Set(), logWindow: null,
    // Maintenance task being edited on the device panel: { ieee, id } or null.
    mtEdit: null,
    // Network > Broker: which stale retained messages show ("all" or a reason), and whether past the first page.
    retFilter: "all", retAll: false,
    // Network > Broker statistics: { data, at, busy } from api/broker.
    broker: null,
    logMode: ["incidents", "problems"].includes(store.get("z2mt.logMode")) ? store.get("z2mt.logMode") : "all", openIncidents: new Set(),
  };

  // ------------------------------------------------------------ Simple and Advanced mode
  // The app keeps the mode (ui_mode.py), so it follows the user to every browser. Simple hides the
  // expert pages and uses plain words; nothing is removed. UI.local holds a choice the app could not
  // save (the demo home refuses every change): it lasts until the page is closed.
  const UI = { local: null, expert: null };
  const uiMode = () => UI.local || (state.data?.ui_mode === "simple" ? "simple" : "advanced");
  const isSimple = () => uiMode() === "simple";
  // Sub-tabs Simple leaves out. A link or button that names one still opens it.
  const SIMPLE_HIDES = { network: new Set(["coordinator", "broker", "radio", "groups", "bindings"]), upkeep: new Set(["models", "costs", "community"]) };
  const simpleHides = (view, sub) => isSimple() && !!SIMPLE_HIDES[view]?.has(sub);
  // Parts of a device's page Simple leaves out, until a link asks for one or the user asks for them on that device.
  const EXPERT_TABS = new Set(["messages", "reporting", "bindings"]);
  const expertOn = (d) => !isSimple() || UI.expert === d?.ieee;
  const expertNote = (d) => (expertOn(d) || d.type === "Coordinator" || d.status === "removed" || d.instance === "matter" || dbmNet(d) ? "" : `<div class="card-content muted expert-note">${th("mode.device_note")} <button class="btn" data-act="dev-expert" data-ieee="${esc(d.ieee)}">${th("mode.device_show")}</button></div>`);
  const syncMode = () => {
    // The app's answer has caught up with a choice made here: from now on the app's answer leads again.
    if (UI.local && state.data?.ui_mode === UI.local) UI.local = null;
    const mode = uiMode();
    document.querySelectorAll("#modeSeg [data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
    $("#modeLabel").textContent = t(mode === "simple" ? "mode.to_advanced" : "mode.to_simple");
    const sel = document.getElementById("modeSel"); if (sel && sel !== document.activeElement) sel.value = mode;
  };
  const setMode = async (mode) => {
    if (mode !== "simple" && mode !== "advanced") return;
    const was = uiMode();
    if (mode === was) { syncMode(); return; }
    UI.local = mode; UI.expert = null;
    // Going to Simple from a page it hides: show the first page it keeps.
    if (mode === "simple") Object.keys(SIMPLE_HIDES).forEach((v) => calmSub(v));
    if (!state.open) syncHash();
    render(); if (state.open) renderMore(true);
    // The map and the floor plan keep what they drew: give them the new row of sub-tabs.
    const nav = $("#view .sub-tabs"), owner = state.view === "updates" ? "upkeep" : state.view;
    if (nav && SUBS[owner]) { nav.outerHTML = subNav(owner); fadeEdges(); }
    snack(t(mode === "simple" ? "mode.now_simple" : "mode.now_advanced"));
    try { await api("api/ui_mode", { mode }); } catch (err) { /* kept for this visit only */ }
  };
  // A sub-tab Simple hides is left for the first one it keeps (a click on the tab itself, or the switch to Simple).
  const calmSub = (view) => { if (simpleHides(view, state.sub[view])) { state.sub[view] = SUBS[view].find((k) => !SIMPLE_HIDES[view].has(k)); store.set(`z2mt.sub.${view}`, state.sub[view]); } };

  // Scrolling that glides, unless the system asks for less motion.
  const calmMotion = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const glide = () => (calmMotion() ? "auto" : "smooth");
  const TOUCH = () => window.matchMedia?.("(pointer: coarse)").matches;
  const PHONE = () => window.matchMedia?.("(max-width: 600px)").matches;
  const usePane = () => state.layout === "pane" && window.innerWidth >= 1100;
  const usePage = () => state.layout === "page";
  // The page's Overview shows these tabs side by side, so each counts as shown while Overview is open.
  const OVERVIEW_TABS = ["info", "health", "trends", "battery", "reporting", "bindings"];
  const tabShown = (k) => state.moreTab === k || (usePage() && state.moreTab === "overview" && OVERVIEW_TABS.includes(k));
  let paneMode = usePane();
  window.addEventListener("resize", () => {
    clearTimeout(window._rz);
    window._rz = setTimeout(() => { const now = usePane(); if (now !== paneMode) { paneMode = now; if (state.view === "devices") renderDevices(); if (!now) { $("#page").classList.remove("wide"); if (state.open) renderMore(true); } } if (state.view === "devices") fitDevTable(); }, 150);
  });

  // ------------------------------------------------------------ theme + snackbar
  const THEMES = ["auto", "light", "dark"];
  let theme = THEMES.includes(store.get("z2mt.theme")) ? store.get("z2mt.theme") : "auto";
  const applyTheme = () => {
    if (theme === "auto") document.documentElement.removeAttribute("data-theme"); else document.documentElement.setAttribute("data-theme", theme);
    $("#themeLabel").textContent = t("menu.theme", { theme: t(`theme.${theme}`) });
    { const bar = getComputedStyle(document.documentElement).getPropertyValue("--card").trim() || "#ffffff"; document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", bar)); }
  };
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", () => applyTheme());
  let snackT;
  // A short message at the bottom of the screen. Pass undo (an async function) to add an Undo button; the
  // message then stays 8 s. An error passes a longer time itself, so it can be read before it goes.
  // A snackbar with Undo stays at least this long.
  const UNDO_MS = 10000;
  const snack = (msg, ms = 2600, undo = null) => {
    const s = $("#snack"); s.textContent = msg; s.classList.toggle("has-act", !!undo);
    if (undo) {
      const b = document.createElement("button"); b.className = "btn"; b.type = "button"; b.textContent = t("common.undo");
      b.addEventListener("click", async () => { s.classList.remove("show"); try { await undo(); } catch (err) { snack(err.message, ERR_MS); } });
      s.append(b); ms = Math.max(ms, UNDO_MS);
    }
    s.classList.add("show"); clearTimeout(snackT); snackT = setTimeout(() => s.classList.remove("show"), ms);
  };
  const ERR_MS = 6000;
  // Undo for Snooze and Ignore: bring the given [ieee, kind] problems back.
  // Undo for Forget: the app holds a forgotten device for a few minutes and can put it back as it was.
  const unforget = (ieees) => async () => { const r = await api("api/forget_undo", { ieees }); snack(r.restored.length ? t("forget.restored", { n: r.restored.length }) : t("forget.undo_gone"), r.restored.length ? 2600 : ERR_MS); load(); };
  const unmuteAll = (pairs) => async () => { for (const [ieee, kind] of pairs) await api("api/mute", { ieee, kind, muted: false }); snack(t("snack.unmuted")); load(); };
  // The same for a problem hidden by its key (a ghost router, which is in no device list).
  const restoreAdvice = (key) => async () => { await api("api/advice/dismiss", { key, restore: true }); snack(t("snack.unmuted")); load(); };

  // ------------------------------------------------------------ data
  const visible = () => (state.data ? state.data.devices.filter((d) => d.type !== "Coordinator") : []);
  const setLive = (ok, err) => {
    $("#live").classList.toggle("down", !ok);
    $("#liveText").textContent = ok && state.data?.demo ? t("demo.live") : ok ? t("app.live", { networks: (state.data?.instances || []).map(netLabel).join(", ") }) : t("app.disconnected");
    // When requests started failing; the banner changes once that has lasted a while.
    state.down = ok ? null : state.down || Date.now();
    connBanner(ok, err);
  };
  // The banner under the tabs. Red: the app can't be reached (or the page failed to draw). Amber: what is on
  // screen is older data, either the copy kept in this browser (state.stale, see offline.js) or live data
  // from before requests began to fail, and it names the time that data is from.
  const connBanner = (ok, err) => {
    const at = offlineBannerAt(state, Date.now());
    const show = !ok || !!state.stale;
    $("#conn").classList.toggle("show", show);
    if (!show) return;
    $("#conn").style.setProperty("--a", at ? "var(--warning)" : "var(--error)");
    const time = at ? (new Date(at).toDateString() === new Date().toDateString() ? fmtTime(at) : fmtDate(at / 1000)) : "";
    $("#connText").innerHTML = at ? `<b>${th("offline.title", { time: esc(time) })}</b><br>${th(state.stale ? "offline.waiting" : "offline.lost")}`
      : `<b>${th("app.unreachable")}</b> ${th("app.retrying", { error: esc(err || "") })}`;
  };
  // background: a timer asked, not the user. Such a redraw leaves a field being typed in alone.
  // Only the newest call's reply is used: an older one that arrives late would put back older data.
  let loadSeq = 0;
  // All the page data. The app names each build of it (ETag): sent back, an unchanged build comes as an
  // empty 304 and the copy the page has is kept. The same name is `since` for api/delta (see sync).
  const fetchAll = async () => {
    const have = state.data && state.token && !state.stale ? state.token : null;
    const r = await fetch("api/devices", { cache: "no-store", headers: have ? { "If-None-Match": `"${have}"` } : {} });
    if (r.status === 304 && have && have === state.token && state.data) return state.data;
    let data = null; try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok || !data) throw new Error((data && data.error) || ([502, 503, 504].includes(r.status) ? t("app.not_answering") : `HTTP ${r.status}`));
    const tag = /^"([0-9a-f]{8}-\d+)"$/.exec(r.headers.get("ETag") || "");
    return { data, token: tag ? tag[1] : null };
  };
  const load = async (background = false) => {
    const seq = ++loadSeq;
    let data, token = state.token;
    try {
      const got = await fetchAll();
      if (seq !== loadSeq) return;
      if (got === state.data) data = got; else ({ data, token } = got);
      if (state.view === "updates") { state.otaAt = Date.now(); state.ota = await api("api/ota").catch(() => state.ota); }
    } catch (err) { if (seq === loadSeq) setLive(false, err.message); return; }
    if (seq !== loadSeq) return;
    state.token = token;
    adopt(data, background);
  };
  // delta-merge:start
  // api/delta's answer laid over the page data: changed devices replace their old entry in place, new
  // ones go at the end, removed ones go, changed top-level keys replace theirs. Returns the same object
  // when nothing changed, and null for anything it can't be sure of (the caller then loads everything).
  const mergeDelta = (data, d) => {
    const plain = (x) => !!x && typeof x === "object" && !Array.isArray(x);
    if (!plain(data) || !Array.isArray(data.devices) || !plain(d) || d.full !== false || typeof d.token !== "string") return null;
    if (!plain(d.devices) || !Array.isArray(d.removed) || !plain(d.sections) || "devices" in d.sections) return null;
    const ids = Object.keys(d.devices);
    if (!ids.length && !d.removed.length && !Object.keys(d.sections).length) return data;
    if (ids.some((id) => !plain(d.devices[id]) || d.devices[id].ieee !== id)) return null;
    const gone = new Set(d.removed), seen = new Set(), devices = [];
    for (const dev of data.devices) {
      if (gone.has(dev.ieee) && !(dev.ieee in d.devices)) continue;
      if (dev.ieee in d.devices) seen.add(dev.ieee);
      devices.push(d.devices[dev.ieee] || dev);
    }
    for (const id of ids) if (!seen.has(id)) devices.push(d.devices[id]);
    if (typeof d.count !== "number" || d.count !== devices.length) return null;
    return { ...data, ...d.sections, devices };
  };
  // delta-merge:end
  // Only what changed since the page data the page has. idle: asked by the 5-second timer, which wants
  // nothing built while the data version is the one it has. Any doubt: load everything.
  const sync = async (idle = false) => {
    if (!state.data || !state.token || state.stale) return load(true);
    const seq = ++loadSeq;
    let d;
    try { d = await api(`api/delta?since=${encodeURIComponent(state.token)}${idle ? `&version=${encodeURIComponent(state.version)}` : ""}`); }
    catch (err) { return seq === loadSeq ? load(true) : undefined; }
    if (seq !== loadSeq) return;
    const merged = mergeDelta(state.data, d);
    if (!merged) return load(true);
    if (merged === state.data) { if (!idle) state.loadedAt = Date.now(); if (!state.broken) setLive(true); return; }
    state.token = d.token;
    adopt(merged, true);
  };
  // The once-a-minute refresh: what changed, and every tenth time everything, as a safety net.
  let refreshes = 0;
  const refresh = () => (++refreshes % 10 ? sync() : load(true));
  const adopt = (data, background) => {
    keepDirtyStock(data);
    keepDirtySpares(data);
    state.data = data; state.stale = null;
    document.body.dataset.stack = data.stack || "z2m";
    state.byIeee = new Map((data.devices || []).map((d) => [d.ieee, d]));
    state.version = data.version; state.loadedAt = Date.now();
    // A page that fails to draw is a fault here, not an app that can't be reached: say so and keep it
    // on screen (poll leaves the banner alone) until a later load draws again.
    try { render(background === true); state.broken = false; setLive(true); offlineKeep(data); }
    catch (err) { console.error("Shepherd: drawing the page failed", err); state.broken = true; setLive(false, err.message); }
  };
  // Demo mode: the page shows an invented home (the app builds it, which takes a few seconds). The page is
  // loaded afresh after the switch, so nothing read from one home is left on screen beside the other.
  const setDemo = async (on) => {
    if (on) snack(t("demo.building"), 60000);
    try { await api("api/demo", { demo_mode: on }); location.reload(); }
    catch (err) { snack(err.message, ERR_MS); if (state.view === "settings") renderSettings(false); }
  };
  const poll = async () => {
    if (state.data && state.token && !state.stale) await sync(true);
    else try { const { version } = await api("api/version"); if (version !== state.version) await load(true); else if (!state.broken) setLive(true); } catch (err) { setLive(false, err.message); }
    // Broker statistics change every few seconds without a new version: refresh them while their tab is open.
    if (state.view === "network" && state.sub.network === "broker" && !document.hidden && (!state.broker?.at || Date.now() - state.broker.at > 25000)) loadBroker();
  };

  // ------------------------------------------------------------ sorting + filtering
  const DEFAULT_DIR = { last_seen: -1, signal: -1 };
  const sortDir = () => state.dir || DEFAULT_DIR[state.sort] || 1;
  const CHIPS = [
    ["all", "devices.chip.all", (d) => d.status !== "removed" && !d.frozen],
    ["attention", "devices.chip.attention", (d) => d.status !== "removed" && !d.frozen && !d.stored && !d.off_duty && (statusOf(d) !== "active" || warnings(d).length > 0)],
    ["offline", "devices.chip.offline", (d) => statusOf(d) === "offline"],
    ["ghost", "devices.chip.ghost", (d) => statusOf(d) === "ghost"],
    ["battery", "devices.chip.battery", (d) => d.status !== "removed" && !d.frozen && typeof d.battery === "number"],
    ["critical", "devices.chip.critical", (d) => d.status !== "removed" && !d.frozen && !!d.critical],
    ["stored", "devices.chip.stored", (d) => d.status !== "removed" && !!d.stored],
    ["removed", "devices.chip.removed", (d) => d.status === "removed" || !!d.frozen],
  ];
  // The four filters people use daily stay as chips. The rest, and the protocol, sit in the More filters menu;
  // one that is picked there shows as a chip too, so the list never hides why it is short.
  const MAIN_CHIPS = ["all", "attention", "offline", "battery"];
  // The chosen filter and protocol are remembered between visits. A search is not: a forgotten word would hide devices.
  // The stored value is the list's own key, never the caller's string: k can come from the page address.
  const setChip = (k) => { state.chip = (CHIPS.find((c) => c[0] === k) || CHIPS[0])[0]; store.set("z2mt.chip", state.chip); };
  const setProto = (p) => { state.proto = p || "all"; store.set("z2mt.proto", state.proto); };
  const protoNow = () => (multiProto() && (state.data.protocols || []).includes(state.proto) ? state.proto : "all");
  const filtered = () => {
    const pred = (CHIPS.find((c) => c[0] === state.chip) || CHIPS[0])[2];
    const proto = protoNow();
    const list = visible().filter(pred).filter((d) => proto === "all" || d.protocol === proto).filter(matchesQuery(queryTerms()));
    const clean = (v) => (v ? String(v).replace(/^[^\p{L}\p{N}]+/u, "") || null : null);
    const time = (v) => { const t = v ? Date.parse(v) : NaN; return isNaN(t) ? null : t; };
    const order = { ghost: 0, offline: 1, active: 2, offduty: 2.5, frozen: 3, removed: 4 };
    const keyFns = {
      name: (d) => clean(nameOf(d)), area: (d) => clean(d.area), model: (d) => clean(deviceLine(d)),
      status: (d) => { const st = statusOf(d), w = topWarning(d); return st !== "active" ? order[st] * 10 : w ? (severe(w, d) ? 15 : 20) : 21; },
      battery: (d) => (d.status === "removed" ? null : typeof d.battery === "number" ? d.battery : powerOf(d) ? 101 : null),
      signal: (d) => lqiOf(d), last_seen: (d) => time(d.last_seen),
    };
    const key = keyFns[state.sort] || keyFns.name;
    const dir = sortDir();
    const byName = (a, b) => { const x = clean(nameOf(a)), y = clean(nameOf(b)); if (x === null || y === null) return x === y ? collator.compare(a.ieee, b.ieee) : x === null ? 1 : -1; return collator.compare(x, y); };
    return list.map((d) => [key(d), d]).sort(([x, a], [y, b]) => {
      if (x === null || y === null) return x === y ? byName(a, b) : x === null ? 1 : -1;
      return (typeof x === "number" ? x - y : collator.compare(x, y)) * dir || byName(a, b);
    }).map(([, d]) => d);
  };

  // ------------------------------------------------------------ ticked devices
  // Row checkboxes in the Devices list pick devices for the selection bar's actions. Each action adds
  // itself to SEL_ACTIONS as [action, label key, icon, enabled(n)]. Ticks last until cleared or reload.
  state.picked = new Set();
  // Phone: tick boxes show only in Select mode (or while something is ticked). Wider screens always show them.
  state.selMode = false;
  const selPhone = () => matchMedia("(max-width: 600px)").matches;
  const selOn = () => state.selMode || state.picked.size > 0;
  const SEL_ACTIONS = [];
  const SEL_MAIN = ["snooze-picked", "area-picked", "store-picked"];
  const pickedList = () => [...state.picked].filter((ieee) => state.byIeee?.has(ieee));
  const selBarHtml = () => {
    const n = pickedList().length;
    if (!n) return "";
    // Three actions sit on the bar; the rest are in a More menu, so the bar stays one line on a phone.
    const btn = ([act, label, icon, ok]) => `<button class="btn" data-act="${act}" ${ok(n) ? "" : "disabled"}${SEL_MAIN.includes(act) ? `>${ic(icon, "s18")}` : ' role="menuitem">'}${th(label)}</button>`;
    const main = SEL_MAIN.map((a) => SEL_ACTIONS.find((x) => x[0] === a)).filter(Boolean), more = SEL_ACTIONS.filter((x) => !SEL_MAIN.includes(x[0]));
    return `<div class="sel-bar" role="region" aria-label="${esc(t("select.bar"))}"><b aria-live="polite">${th("select.n", { n })}</b><span class="spacer"></span>${main.map(btn).join("")}${more.length ? `<details class="ib-more sel-more"><summary class="btn">${th("select.more")}${ic("chevron-down", "s18")}</summary><div class="ib-menu" role="menu">${more.map(btn).join("")}</div></details>` : ""}<button class="icon-btn" data-act="pick-clear" aria-label="${esc(t("select.clear"))}" title="${esc(t("select.clear"))}">${ic("close", "s20")}</button></div>`;
  };
  const syncPicks = () => {
    const bar = $("#selBar");
    if (bar) bar.innerHTML = selBarHtml();
    const boxes = [...document.querySelectorAll(".dt [data-pick]")];
    boxes.forEach((b) => { b.checked = state.picked.has(b.dataset.pick); });
    document.querySelectorAll(".dt").forEach((x) => x.classList.toggle("sel-on", selOn()));
    document.querySelector(".sel-toggle")?.setAttribute("aria-pressed", String(selOn()));
    const all = $("#pickAll");
    if (all) { const on = boxes.filter((b) => b.checked).length; all.checked = on > 0 && on === boxes.length; all.indeterminate = on > 0 && on < boxes.length; }
  };
  document.addEventListener("change", (e) => {
    const box = e.target.closest?.("[data-pick]");
    if (box) { if (box.checked) state.picked.add(box.dataset.pick); else state.picked.delete(box.dataset.pick); syncPicks(); return; }
    if (e.target.id === "pickAll") { document.querySelectorAll(".dt [data-pick]").forEach((b) => { if (e.target.checked) state.picked.add(b.dataset.pick); else state.picked.delete(b.dataset.pick); }); syncPicks(); }
  });
  // Space on a focused row ticks it; Enter still opens it.
  document.addEventListener("keydown", (e) => {
    if (e.key !== " " || !e.target.matches?.("tr[data-open]")) return;
    const box = e.target.querySelector("[data-pick]");
    if (!box) return;
    e.preventDefault();
    box.checked = !box.checked;
    box.dispatchEvent(new Event("change", { bubbles: true }));
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.('[data-act="pick-clear"]')) return;
    state.picked.clear(); state.selMode = false;
    syncPicks();
    $("#q")?.focus();
  });

