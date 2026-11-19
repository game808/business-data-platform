'use strict';
load();
refreshPayouts().catch(error => message('读取下游付款失败：'+error.message,true));
