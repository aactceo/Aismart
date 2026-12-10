// Runs once per user at first Plasma login: sets the Nour wallpaper.
var all = desktops();
for (var i = 0; i < all.length; i++) {
    var d = all[i];
    d.wallpaperPlugin = "org.kde.image";
    d.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    d.writeConfig("Image", "file:///usr/share/wallpapers/Nour/contents/images/2560x1440.png");
    d.writeConfig("FillMode", "2");
}
