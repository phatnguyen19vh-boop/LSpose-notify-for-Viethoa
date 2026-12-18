package com.phat.notifyvi.vector;

import android.content.res.AssetManager;
import android.content.res.Configuration;
import android.content.res.XModuleResources;
import android.content.res.XResources;
import android.os.Build;
import android.os.LocaleList;
import android.text.Html;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Iterator;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

import de.robv.android.xposed.IXposedHookInitPackageResources;
import de.robv.android.xposed.IXposedHookZygoteInit;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.callbacks.XC_InitPackageResources;

public final class MainHook implements IXposedHookZygoteInit, IXposedHookInitPackageResources {

    private static final String TAG = "[NotifyViVector]";
    private static volatile String sModulePath;

    @Override
    public void initZygote(StartupParam startupParam) throws Throwable {
        if (startupParam != null) {
            sModulePath = startupParam.modulePath;
        }
    }

    @Override
    public void handleInitPackageResources(XC_InitPackageResources.InitPackageResourcesParam resparam) throws Throwable {
        try {
            if (resparam == null || resparam.res == null || resparam.packageName == null) {
                return;
            }
            String modulePath = sModulePath;
            if (modulePath == null || modulePath.length() == 0) {
                XposedBridge.log(TAG + " modulePath is null/empty; skipping.");
                return;
            }

            String cfgText = readAssetText(modulePath, resparam.res, "vi_config.json");
            if (cfgText == null) {
                XposedBridge.log(TAG + " Cannot read assets/vi_config.json from " + modulePath);
                return;
            }

            JSONObject cfg = new JSONObject(cfgText);
            String targetPkg = cfg.optString("target_package", "");
            String localeFilter = cfg.optString("locale_filter", "vi");
            boolean debugLog = cfg.optBoolean("debug_log", true);

            if (targetPkg.length() == 0 || !targetPkg.equals(resparam.packageName)) {
                return;
            }

            if ("vi".equalsIgnoreCase(localeFilter)) {
                String currentLang = getEffectiveLanguage(resparam.res);
                if (!"vi".equalsIgnoreCase(currentLang)) {
                    if (debugLog) {
                        XposedBridge.log(TAG + " Skip " + targetPkg + " (effective lang=" + currentLang + ", filter=vi)");
                    }
                    return;
                }
            }

            int strApplied = 0;
            int htmlApplied = 0;
            int arrApplied = 0;
            int missing = 0;

            String strText = readAssetText(modulePath, resparam.res, "vi_strings.json");
            if (strText != null) {
                JSONObject strRoot = new JSONObject(strText);

                JSONObject plainMap = strRoot.optJSONObject("plain");
                if (plainMap != null) {
                    Iterator<String> keys = plainMap.keys();
                    while (keys.hasNext()) {
                        String key = keys.next();
                        int id = resparam.res.getIdentifier(key, "string", targetPkg);
                        if (id != 0) {
                            resparam.res.setReplacement(id, plainMap.optString(key, ""));
                            strApplied++;
                        } else {
                            missing++;
                        }
                    }
                }

                JSONObject htmlMap = strRoot.optJSONObject("html");
                if (htmlMap != null) {
                    Iterator<String> keys = htmlMap.keys();
                    while (keys.hasNext()) {
                        String key = keys.next();
                        int id = resparam.res.getIdentifier(key, "string", targetPkg);
                        if (id != 0) {
                            String rawHtml = htmlMap.optString(key, "");
                            CharSequence spanned = fromHtmlCompat(rawHtml);
                            resparam.res.setReplacement(id, spanned);
                            htmlApplied++;
                        } else {
                            missing++;
                        }
                    }
                }
            }

            String arrText = readAssetText(modulePath, resparam.res, "vi_arrays.json");
            if (arrText != null) {
                JSONObject arrRoot = new JSONObject(arrText);
                Iterator<String> keys = arrRoot.keys();
                while (keys.hasNext()) {
                    String key = keys.next();
                    JSONArray jArr = arrRoot.optJSONArray(key);
                    if (jArr == null) {
                        continue;
                    }
                    int id = resparam.res.getIdentifier(key, "array", targetPkg);
                    if (id != 0) {
                        String[] values = new String[jArr.length()];
                        for (int i = 0; i < jArr.length(); i++) {
                            values[i] = jArr.optString(i, "");
                        }
                        resparam.res.setReplacement(id, values);
                        arrApplied++;
                    } else {
                        missing++;
                    }
                }
            }

            if (debugLog) {
                XposedBridge.log(
                        TAG + " Applied for " + targetPkg
                                + " | plain=" + strApplied
                                + ", html=" + htmlApplied
                                + ", arrays=" + arrApplied
                                + ", missing_in_app=" + missing
                                + ", filter=" + localeFilter
                );
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Error: " + Log.getStackTraceString(t));
        }
    }

    @SuppressWarnings("deprecation")
    private static CharSequence fromHtmlCompat(String html) {
        if (Build.VERSION.SDK_INT >= 24) {
            return Html.fromHtml(html, Html.FROM_HTML_MODE_LEGACY);
        }
        return Html.fromHtml(html);
    }

    @SuppressWarnings("deprecation")
    private static String getEffectiveLanguage(XResources res) {
        try {
            Configuration c = res.getConfiguration();
            if (c != null) {
                if (Build.VERSION.SDK_INT >= 24) {
                    LocaleList locales = c.getLocales();
                    if (locales != null && !locales.isEmpty()) {
                        Locale loc = locales.get(0);
                        if (loc != null && loc.getLanguage() != null) {
                            return loc.getLanguage();
                        }
                    }
                } else if (c.locale != null && c.locale.getLanguage() != null) {
                    return c.locale.getLanguage();
                }
            }
        } catch (Throwable ignored) {
        }
        Locale def = Locale.getDefault();
        return def != null && def.getLanguage() != null ? def.getLanguage() : "";
    }

    private static String readAssetText(String modulePath, XResources origRes, String assetName) {
        InputStream is = null;
        try {
            XModuleResources modRes = XModuleResources.createInstance(modulePath, origRes);
            if (modRes != null) {
                AssetManager am = modRes.getAssets();
                if (am != null) {
                    is = am.open(assetName);
                    return readAllUtf8(is);
                }
            }
        } catch (Throwable ignored) {
        } finally {
            closeQuietly(is);
        }

        ZipFile zf = null;
        InputStream zis = null;
        try {
            zf = new ZipFile(modulePath);
            ZipEntry entry = zf.getEntry("assets/" + assetName);
            if (entry != null) {
                zis = zf.getInputStream(entry);
                return readAllUtf8(zis);
            }
        } catch (Throwable t) {
            XposedBridge.log(TAG + " Zip fallback failed for " + assetName + ": " + t.getMessage());
        } finally {
            closeQuietly(zis);
            if (zf != null) {
                try {
                    zf.close();
                } catch (IOException ignored) {
                }
            }
        }
        return null;
    }

    private static String readAllUtf8(InputStream is) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = is.read(buf)) != -1) {
            bos.write(buf, 0, n);
        }
        return new String(bos.toByteArray(), StandardCharsets.UTF_8);
    }

    private static void closeQuietly(InputStream is) {
        if (is != null) {
            try {
                is.close();
            } catch (IOException ignored) {
            }
        }
    }
}
