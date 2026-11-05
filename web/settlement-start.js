'use strict';
// All extensions have registered before any data is loaded or rendered.
load();
refreshPayouts().catch(error => message('读取下游付款失败：'+error.message,true));
