package android.content.res;

import android.util.DisplayMetrics;

public class XModuleResources extends Resources {
    @SuppressWarnings("deprecation")
    private XModuleResources(AssetManager assets, DisplayMetrics metrics, Configuration config) {
        super(assets, metrics, config);
    }

    public static XModuleResources createInstance(String path, XResources origRes) {
        return null;
    }

    public XResForwarder fwd(int id) {
        return null;
    }
}
