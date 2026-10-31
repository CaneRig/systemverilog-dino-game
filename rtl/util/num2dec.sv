module num2dec #(
    parameter WIDTH,
              DEC_WIDTH
) (
    input[WIDTH-1: 0] i_number,
    input[DEC_WIDTH*3-1: 0] o_dec
);
    localparam DCF_WIDTH = 
    logic[BCD+WDI-1: 0] bcd;

    always_comb begin
        bcd <= '0;

        for (int i=0; i < WIDTH; ++i) begin
            
        end
    end
endmodule