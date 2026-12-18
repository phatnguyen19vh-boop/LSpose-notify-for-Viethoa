SKIPUNZIP=0

ui_print "- Cai dat RRO overlay..."
if [ -d "$MODPATH/system/product/overlay" ]; then
  set_perm_recursive "$MODPATH/system/product/overlay" 0 0 0755 0644
fi
if [ -f "$MODPATH/service.sh" ]; then
  set_perm "$MODPATH/service.sh" 0 0 0755
fi
if [ -f "$MODPATH/action.sh" ]; then
  set_perm "$MODPATH/action.sh" 0 0 0755
fi
ui_print "- Hoan tat. Khoi dong lai may de he thong nap overlay."
