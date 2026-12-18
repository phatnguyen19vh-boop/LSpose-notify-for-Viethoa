package com.phat.notifyvi.vector;

import android.app.Activity;
import android.content.res.Resources;
import android.graphics.Color;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.Window;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.RelativeLayout;

import java.lang.ref.WeakReference;
import java.util.Collections;
import java.util.Locale;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/**
 * Add-on chặn quảng cáo banner (AdMob / Google Mobile Ads) và thu gọn khoảng trắng
 * dành riêng cho Notify for Xiaomi (com.mc.xiaomi1) trong module Vector/LSPosed.
 *
 * Lưu ý: Chỉ chặn banner / native feed loadAd và ẩn khung banner; không can thiệp
 * kiểm tra bản quyền PRO hay quảng cáo thưởng (Rewarded/Interstitial) để tránh treo nút.
 */
public class AdBlockHook implements IXposedHookLoadPackage {

    private static final String TARGET_PACKAGE = "com.mc.xiaomi1";
    private static final String TAG = "[NotifyViVector][AdBlock] ";
    private static final int MAX_TREE_DEPTH = 20;
    private static final int MAX_PARENT_LEVELS = 2;

    private static final String[] BANNER_VIEW_CLASSES = new String[] {
            "com.google.android.gms.ads.BaseAdView",
            "com.google.android.gms.ads.AdView",
            "com.google.android.gms.ads.admanager.AdManagerAdView",
            "com.google.android.gms.ads.nativead.NativeAdView",
            "com.google.android.gms.ads.formats.UnifiedNativeAdView"
    };

    private static final String[] AD_LOADER_CLASSES = new String[] {
            "com.google.android.gms.ads.AdLoader"
    };

    // Chỉ khớp các ID khung quảng cáo rõ ràng, tránh ẩn nhầm thẻ cảnh báo / address / advanced.
    private static final Pattern AD_ID_PATTERN = Pattern.compile(
            "(^|_)(adview|ad_view|admob|ad_mob|ad_banner|banner_ad|ad_container|ads_container|"
                    + "adcontainer|adviewcontainer|bannerad|admobbanner|adframe|adwrapper|adlayout|"
                    + "adslot|adholder|ad_holder|ad_frame|ad_wrapper|ad_layout|ad_slot|"
                    + "footer_ad|bottom_ad|ads_layout|ads_wrapper|ad_unit|ad_root)(_|$)"
    );

    private static volatile Handler sMainHandler;

    private static Handler getMainHandler() {
        Handler h = sMainHandler;
        if (h == null) {
            Looper mainLooper = Looper.getMainLooper();
            if (mainLooper != null) {
                h = new Handler(mainLooper);
                sMainHandler = h;
            }
        }
        return h;
    }

    private static void postMain(Runnable r) {
        postMain(r, 0L);
    }

    private static void postMain(Runnable r, long delayMs) {
        Handler h = getMainHandler();
        if (h != null) {
            if (delayMs > 0L) {
                h.postDelayed(r, delayMs);
            } else {
                h.post(r);
            }
        }
    }
    private static final Set<String> LOGGED_KEYS =
            Collections.newSetFromMap(new ConcurrentHashMap<String, Boolean>());
    // Chỉ truy cập trên Main Thread.
    private static final WeakHashMap<View, Boolean> WATCHED_VIEWS = new WeakHashMap<View, Boolean>();

    @Override
    public void handleLoadPackage(final XC_LoadPackage.LoadPackageParam lpparam) throws Throwable {
        if (lpparam == null || !TARGET_PACKAGE.equals(lpparam.packageName)) {
            return;
        }

        final ClassLoader cl = lpparam.classLoader;
        XposedBridge.log(TAG + "Initializing banner ad blocker for " + TARGET_PACKAGE);

        int hookedViews = hookBannerViewClasses(cl);
        int hookedLoaders = hookAdLoaderClasses(cl);
        hookActivityResume();

        XposedBridge.log(TAG + "Ready | bannerHooks=" + hookedViews + ", loaderHooks=" + hookedLoaders);
    }

    private static int hookBannerViewClasses(final ClassLoader cl) {
        int hookedCount = 0;

        for (int i = 0; i < BANNER_VIEW_CLASSES.length; i++) {
            final String className = BANNER_VIEW_CLASSES[i];
            try {
                final Class<?> cls = XposedHelpers.findClassIfExists(className, cl);
                if (cls == null) {
                    continue;
                }

                // Chặn tải quảng cáo banner/native ngay trước khi gửi request.
                Set<XC_MethodHook.Unhook> loadHooks = XposedBridge.hookAllMethods(
                        cls,
                        "loadAd",
                        new XC_MethodHook() {
                            @Override
                            protected void beforeHookedMethod(MethodHookParam param) {
                                try {
                                    param.setResult(null);
                                    logOnce("block_load:" + className, "Blocked loadAd on " + className);
                                    if (param.thisObject instanceof View) {
                                        scheduleCollapse((View) param.thisObject, "loadAd:" + className);
                                    }
                                } catch (Throwable t) {
                                    logOnce("err_load:" + className, "Error in loadAd hook: " + t);
                                }
                            }
                        }
                );
                hookedCount += loadHooks.size();

                // Ẩn ngay khi AdView được khởi tạo (bắt cả XML inflate lẫn tạo bằng code/Compose).
                Set<XC_MethodHook.Unhook> ctorHooks = XposedBridge.hookAllConstructors(
                        cls,
                        new XC_MethodHook() {
                            @Override
                            protected void afterHookedMethod(MethodHookParam param) {
                                try {
                                    if (param.thisObject instanceof View) {
                                        scheduleCollapse((View) param.thisObject, "ctor:" + className);
                                    }
                                } catch (Throwable t) {
                                    logOnce("err_ctor:" + className, "Error in ctor hook: " + t);
                                }
                            }
                        }
                );
                hookedCount += ctorHooks.size();

                // Ngăn resume() bật lại banner.
                Set<XC_MethodHook.Unhook> resumeHooks = XposedBridge.hookAllMethods(
                        cls,
                        "resume",
                        new XC_MethodHook() {
                            @Override
                            protected void beforeHookedMethod(MethodHookParam param) {
                                try {
                                    param.setResult(null);
                                    if (param.thisObject instanceof View) {
                                        scheduleCollapse((View) param.thisObject, "resume:" + className);
                                    }
                                } catch (Throwable t) {
                                    logOnce("err_resume:" + className, "Error in resume hook: " + t);
                                }
                            }
                        }
                );
                hookedCount += resumeHooks.size();

                logOnce("found_cls:" + className,
                        "Hooked class " + className + " (load=" + loadHooks.size()
                                + ", ctor=" + ctorHooks.size()
                                + ", resume=" + resumeHooks.size() + ")");
            } catch (Throwable t) {
                logOnce("err_cls:" + className, "Failed hooking " + className + ": " + t);
            }
        }

        return hookedCount;
    }

    private static int hookAdLoaderClasses(final ClassLoader cl) {
        int hookedCount = 0;

        for (int i = 0; i < AD_LOADER_CLASSES.length; i++) {
            final String className = AD_LOADER_CLASSES[i];
            try {
                final Class<?> cls = XposedHelpers.findClassIfExists(className, cl);
                if (cls == null) {
                    continue;
                }

                XC_MethodHook cancelLoad = new XC_MethodHook() {
                    @Override
                    protected void beforeHookedMethod(MethodHookParam param) {
                        param.setResult(null);
                        logOnce("block_loader:" + className, "Blocked AdLoader request on " + className);
                    }
                };

                hookedCount += XposedBridge.hookAllMethods(cls, "loadAd", cancelLoad).size();
                hookedCount += XposedBridge.hookAllMethods(cls, "loadAds", cancelLoad).size();
            } catch (Throwable t) {
                logOnce("err_loader:" + className, "Failed hooking " + className + ": " + t);
            }
        }

        return hookedCount;
    }

    private static void hookActivityResume() {
        try {
            XposedBridge.hookAllMethods(
                    Activity.class,
                    "onResume",
                    new XC_MethodHook() {
                        @Override
                        protected void afterHookedMethod(MethodHookParam param) {
                            try {
                                if (!(param.thisObject instanceof Activity)) {
                                    return;
                                }
                                Activity activity = (Activity) param.thisObject;
                                final WeakReference<Activity> ref = new WeakReference<Activity>(activity);
                                postMain(new Runnable() {
                                    @Override
                                    public void run() {
                                        scanActivity(ref.get());
                                    }
                                }, 150L);
                                postMain(new Runnable() {
                                    @Override
                                    public void run() {
                                        scanActivity(ref.get());
                                    }
                                }, 800L);
                            } catch (Throwable t) {
                                logOnce("err_act_resume", "Error in Activity.onResume hook: " + t);
                            }
                        }
                    }
            );
        } catch (Throwable t) {
            logOnce("err_hook_act", "Failed hooking Activity.onResume: " + t);
        }
    }

    private static void scanActivity(Activity activity) {
        if (activity == null || activity.isFinishing()) {
            return;
        }
        if (Build.VERSION.SDK_INT >= 17 && activity.isDestroyed()) {
            return;
        }
        Window window = activity.getWindow();
        if (window == null) {
            return;
        }
        View decor = window.getDecorView();
        if (decor == null) {
            return;
        }
        try {
            scanViewTree(decor, 0);
        } catch (Throwable t) {
            logOnce("err_scan", "Error scanning view tree: " + t);
        }
    }

    private static void scanViewTree(View view, int depth) {
        if (view == null || depth > MAX_TREE_DEPTH) {
            return;
        }

        if (isKnownAdView(view)) {
            collapseAdAndWrapper(view, "scan_class:" + view.getClass().getName());
            return;
        }

        if (hasAdResourceId(view)) {
            collapseAdAndWrapper(view, "scan_id:" + safeEntryName(view));
            return;
        }

        if (view instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) view;
            int count = vg.getChildCount();
            for (int i = 0; i < count; i++) {
                try {
                    scanViewTree(vg.getChildAt(i), depth + 1);
                } catch (Throwable ignored) {
                    // Bỏ qua view lỗi để không ảnh hưởng giao diện chính.
                }
            }
        }
    }

    private static void scheduleCollapse(final View view, final String reason) {
        if (view == null) {
            return;
        }
        if (Looper.myLooper() == Looper.getMainLooper()) {
            collapseAdAndWrapper(view, reason);
        } else {
            final WeakReference<View> ref = new WeakReference<View>(view);
            postMain(new Runnable() {
                @Override
                public void run() {
                    View v = ref.get();
                    if (v != null) {
                        collapseAdAndWrapper(v, reason);
                    }
                }
            });
        }
    }

    private static void collapseAdAndWrapper(final View adView, String reason) {
        if (adView == null) {
            return;
        }
        applyCollapseAndWatch(adView);
        logOnce("collapsed:" + reason, "Collapsed ad view (" + reason + ") -> " + adView.getClass().getName());

        // Thu gọn khung bao rỗng (tối đa 2 cấp) để mất luôn dải trắng/đệm dưới đáy.
        View current = adView;
        for (int level = 0; level < MAX_PARENT_LEVELS; level++) {
            ViewParent vp = current.getParent();
            if (!(vp instanceof ViewGroup)) {
                break;
            }
            ViewGroup parent = (ViewGroup) vp;
            if (parent.getId() == android.R.id.content) {
                break;
            }

            boolean isAdWrapperId = hasAdResourceId(parent);
            boolean isSimpleWrapper = (parent instanceof FrameLayout
                    || parent instanceof LinearLayout
                    || parent instanceof RelativeLayout);

            if (isAdWrapperId || (isSimpleWrapper && containsOnlyAdChildren(parent, current))) {
                applyCollapseAndWatch(parent);
                String pInfo = parent.getClass().getSimpleName() + "#" + safeEntryName(parent);
                logOnce("collapsed_parent:" + pInfo, "Collapsed ad wrapper -> " + pInfo);
                current = parent;
            } else {
                break;
            }
        }
    }

    private static void applyCollapseAndWatch(View view) {
        applyCollapseOnly(view);

        if (WATCHED_VIEWS.containsKey(view)) {
            return;
        }
        WATCHED_VIEWS.put(view, Boolean.TRUE);
        view.addOnLayoutChangeListener(new View.OnLayoutChangeListener() {
            @Override
            public void onLayoutChange(final View v, int left, int top, int right, int bottom,
                                       int oldLeft, int oldTop, int oldRight, int oldBottom) {
                if (v.getVisibility() != View.GONE) {
                    postMain(new Runnable() {
                        @Override
                        public void run() {
                            if (v.getVisibility() != View.GONE) {
                                applyCollapseOnly(v);
                            }
                        }
                    });
                }
            }
        });
    }

    private static void applyCollapseOnly(View view) {
        if (view.getVisibility() != View.GONE) {
            view.setVisibility(View.GONE);
        }
        view.setMinimumHeight(0);
        view.setMinimumWidth(0);
        view.setPadding(0, 0, 0, 0);
        view.setBackgroundColor(Color.TRANSPARENT);

        ViewGroup.LayoutParams lp = view.getLayoutParams();
        if (lp != null) {
            boolean changed = false;
            if (lp.height != 0) {
                lp.height = 0;
                changed = true;
            }
            if (lp instanceof LinearLayout.LayoutParams) {
                LinearLayout.LayoutParams llp = (LinearLayout.LayoutParams) lp;
                if (llp.weight != 0f) {
                    llp.weight = 0f;
                    changed = true;
                }
            }
            if (lp instanceof ViewGroup.MarginLayoutParams) {
                ViewGroup.MarginLayoutParams mlp = (ViewGroup.MarginLayoutParams) lp;
                if (mlp.topMargin != 0 || mlp.bottomMargin != 0
                        || mlp.leftMargin != 0 || mlp.rightMargin != 0) {
                    mlp.topMargin = 0;
                    mlp.bottomMargin = 0;
                    mlp.leftMargin = 0;
                    mlp.rightMargin = 0;
                    changed = true;
                }
            }
            if (changed) {
                view.setLayoutParams(lp);
            }
        }
    }

    private static boolean containsOnlyAdChildren(ViewGroup vg, View knownAdView) {
        int count = vg.getChildCount();
        if (count == 0 || count > 3) {
            return false;
        }
        for (int i = 0; i < count; i++) {
            View child = vg.getChildAt(i);
            if (child == knownAdView) {
                continue;
            }
            if (!isKnownAdView(child) && !hasAdResourceId(child)) {
                return false;
            }
        }
        return true;
    }

    private static boolean isKnownAdView(View view) {
        Class<?> cls = view.getClass();
        while (cls != null && cls != View.class && cls != Object.class) {
            String name = cls.getName();
            for (int i = 0; i < BANNER_VIEW_CLASSES.length; i++) {
                if (BANNER_VIEW_CLASSES[i].equals(name)) {
                    return true;
                }
            }
            cls = cls.getSuperclass();
        }
        return false;
    }

    private static boolean hasAdResourceId(View view) {
        String entry = safeEntryName(view);
        if (entry == null || entry.length() == 0) {
            return false;
        }
        return AD_ID_PATTERN.matcher(entry.toLowerCase(Locale.ROOT)).find();
    }

    private static String safeEntryName(View view) {
        int id = view.getId();
        if (id == View.NO_ID) {
            return "";
        }
        try {
            Resources res = view.getResources();
            return res != null ? res.getResourceEntryName(id) : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static void logOnce(String key, String message) {
        if (LOGGED_KEYS.add(key)) {
            XposedBridge.log(TAG + message);
        }
    }
}
