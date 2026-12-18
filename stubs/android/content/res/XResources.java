package android.content.res;

public class XResources extends Resources {
    @SuppressWarnings("deprecation")
    public XResources() {
        super(null, null, null);
    }

    public void setReplacement(int id, Object replacement) {}

    public void setReplacement(String fullName, Object replacement) {}

    public void setReplacement(String pkg, String type, String name, Object replacement) {}
}
