package de.robv.android.xposed.callbacks;

import android.content.res.XResources;

public abstract class XC_InitPackageResources {
    public static final class InitPackageResourcesParam {
        public String packageName;
        public XResources res;

        public InitPackageResourcesParam() {}
    }
}
